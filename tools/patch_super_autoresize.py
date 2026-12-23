#!/usr/bin/env python3
"""Patch OrangeFox fox_12.1 bootable/recovery/partition.cpp for exact-4KiB pure-GUI /system_image auto-resize (R12.0_8)."""
import os
import pathlib
import re
import sys


MARKER = "Fox_Safe_AutoResize_System_Logical_V2"

INCLUDES_INJECT = """#include <sparse_format.h>
#include <algorithm>
#include <chrono>
#include <limits.h>
#include <map>
#include <vector>
#include <sys/sysmacros.h>
#include <fs_mgr.h>
#include <fs_mgr_dm_linear.h>
#include <liblp/liblp.h>
#include <liblp/builder.h>"""


HELPERS_CPP = r"""
namespace {

// Marker: Fox_Safe_AutoResize_System_Logical_V2
struct FoxExtentSpan {
	uint64_t start_sector;
	uint64_t end_sector;
	std::string owner;
};

struct FoxPartitionSnapshot {
	uint32_t attributes;
	uint32_t group_index;
	std::vector<LpMetadataExtent> extents;
};

static std::string Fox_Shell_Single_Quote(const std::string& s) {
	std::string out = "'";
	for (char c : s) {
		if (c == '\'') {
			out += "'\\''";
		} else {
			out.push_back(c);
		}
	}
	out.push_back('\'');
	return out;
}

static std::string Fox_Basename(const std::string& p) {
	size_t pos = p.find_last_of('/');
	return (pos == std::string::npos) ? p : p.substr(pos + 1);
}

static bool Fox_Starts_With(const std::string& s, const char* prefix) {
	size_t n = strlen(prefix);
	return s.size() >= n && s.compare(0, n, prefix) == 0;
}

static std::string Fox_Get_Lp_Part_Name(const LpMetadataPartition& p) {
	return std::string(p.name, strnlen(p.name, sizeof(p.name)));
}

static uint64_t Fox_Get_Lp_Part_Bytes(const android::fs_mgr::LpMetadata& meta,
                                      const LpMetadataPartition& p) {
	uint64_t total_sectors = 0;
	for (uint32_t i = 0; i < p.num_extents; ++i) {
		const LpMetadataExtent& e = meta.extents[p.first_extent_index + i];
		total_sectors += e.num_sectors;
	}
	return total_sectors * static_cast<uint64_t>(LP_SECTOR_SIZE);
}

static uint32_t Fox_Slot_Number_For_Suffix(const std::string& suffix) {
	if (suffix == "_b" || suffix == "b") return 1U;
	return 0U;
}

static bool Fox_Align_Up_Checked(uint64_t val, uint64_t align, uint64_t* out) {
	if (!out || align == 0) return false;
	uint64_t rem = val % align;
	if (rem == 0) {
		*out = val;
		return true;
	}
	uint64_t add = align - rem;
	if (val > UINT64_MAX - add) return false;
	*out = val + add;
	return true;
}

static bool Fox_Get_Required_Image_Bytes(const std::string& full_filename,
                                         bool allow_sparse,
                                         uint64_t* out_required_bytes,
                                         bool* out_is_sparse) {
	if (!out_required_bytes || !out_is_sparse) return false;
	*out_is_sparse = false;
	uint64_t file_size = static_cast<uint64_t>(TWFunc::Get_File_Size(full_filename));
	*out_required_bytes = file_size;

	if (!allow_sparse) {
		return true;
	}

	int fd = open(full_filename.c_str(), O_RDONLY | O_CLOEXEC);
	if (fd < 0) {
		gui_msg(Msg(msg::kError, "error_opening_strerr=Error opening: '{1}' ({2})")(full_filename)(strerror(errno)));
		return false;
	}

	sparse_header_t hdr;
	memset(&hdr, 0, sizeof(hdr));
	ssize_t n = read(fd, &hdr, sizeof(hdr));
	close(fd);

	if (n == static_cast<ssize_t>(sizeof(hdr)) && hdr.magic == SPARSE_HEADER_MAGIC) {
		if (hdr.major_version != 1 || hdr.blk_sz < 4096 || (hdr.blk_sz % 4096) != 0 || hdr.total_blks == 0) {
			LOGERR("Invalid sparse image header in '%s' (ver=%u.%u, blk_sz=%u, total_blks=%u)\n",
			       full_filename.c_str(), hdr.major_version, hdr.minor_version, hdr.blk_sz, hdr.total_blks);
			gui_err("sparse_hdr_err=Corrupt or unsupported sparse image header");
			return false;
		}
		uint64_t total_blks = static_cast<uint64_t>(hdr.total_blks);
		uint64_t blk_sz = static_cast<uint64_t>(hdr.blk_sz);
		if (total_blks > (UINT64_MAX / blk_sz)) {
			LOGERR("Sparse image expanded size overflow in '%s'\n", full_filename.c_str());
			gui_err("sparse_hdr_err=Sparse image expanded size overflow");
			return false;
		}
		uint64_t expanded_bytes = total_blks * blk_sz;
		*out_is_sparse = true;
		*out_required_bytes = expanded_bytes;
		LOGINFO("Sparse image '%s': on-disk=%llu bytes, expanded=%llu bytes\n",
		        full_filename.c_str(),
		        static_cast<unsigned long long>(file_size),
		        static_cast<unsigned long long>(expanded_bytes));
	}
	return true;
}

static void Fox_Relocate_Trailing_Avb_Footer_If_Padded(const std::string& bdev_path,
                                                       uint64_t written_bytes,
                                                       uint64_t partition_bytes) {
	if (partition_bytes <= written_bytes || written_bytes < 64ULL) return;
	if ((partition_bytes - written_bytes) >= 4096ULL) return;

	int fd = open(bdev_path.c_str(), O_RDWR | O_CLOEXEC | O_LARGEFILE);
	if (fd < 0) return;

	uint8_t footer[64];
	off64_t src_off = static_cast<off64_t>(written_bytes - 64ULL);
	if (pread64(fd, footer, sizeof(footer), src_off) == static_cast<ssize_t>(sizeof(footer)) &&
	    memcmp(footer, "AVBf", 4) == 0) {
		size_t gap_total = static_cast<size_t>(partition_bytes - written_bytes);
		std::vector<uint8_t> zeros(gap_total, 0);
		uint8_t zero64[64];
		memset(zero64, 0, sizeof(zero64));
		pwrite64(fd, zero64, sizeof(zero64), src_off);
		pwrite64(fd, zeros.data(), zeros.size(), static_cast<off64_t>(written_bytes));
		pwrite64(fd, footer, sizeof(footer), static_cast<off64_t>(partition_bytes - 64ULL));
		fsync(fd);
		LOGINFO("[Super Auto-Resize] Relocated trailing AVBf footer from %llu to %llu on '%s'\n",
		        static_cast<unsigned long long>(written_bytes - 64ULL),
		        static_cast<unsigned long long>(partition_bytes - 64ULL),
		        bdev_path.c_str());
	}
	close(fd);
}

static bool Fox_Audit_Super_Metadata_Safety(
    const android::fs_mgr::LpMetadata& orig_meta,
    const android::fs_mgr::LpMetadata& new_meta,
    const std::string& target_part_name,
    const std::map<std::string, FoxPartitionSnapshot>& non_target_snapshot,
    uint64_t super_phys_bytes,
    uint64_t expected_target_bytes,
    std::string* err_reason) {

	auto fail = [&](const std::string& msg) -> bool {
		if (err_reason) *err_reason = msg;
		LOGERR("[Super Safety Audit] %s\n", msg.c_str());
		return false;
	};

	if (super_phys_bytes == 0 || (super_phys_bytes % LP_SECTOR_SIZE) != 0) {
		return fail("Invalid physical super block size");
	}
	if (orig_meta.block_devices.size() != 1 || new_meta.block_devices.size() != 1) {
		return fail("Multi-device/retrofit super tables are excluded from auto-resize");
	}

	const LpMetadataBlockDevice& orig_bdev = orig_meta.block_devices[0];
	const LpMetadataBlockDevice& new_bdev = new_meta.block_devices[0];
	if (new_bdev.first_logical_sector != orig_bdev.first_logical_sector ||
	    new_bdev.size != orig_bdev.size) {
		return fail("Super block_devices descriptor changed unexpectedly");
	}
	if (new_bdev.size > super_phys_bytes) {
		return fail("LpMetadata super size exceeds physical GPT super partition size");
	}

	uint64_t super_phys_sectors = super_phys_bytes / LP_SECTOR_SIZE;
	uint64_t meta_super_sectors = new_bdev.size / LP_SECTOR_SIZE;
	uint64_t max_safe_sector = std::min<uint64_t>(super_phys_sectors, meta_super_sectors);

	uint64_t metadata_region_bytes =
	    static_cast<uint64_t>(LP_PARTITION_RESERVED_BYTES) +
	    2ULL * static_cast<uint64_t>(LP_METADATA_GEOMETRY_SIZE) +
	    static_cast<uint64_t>(new_meta.geometry.metadata_max_size) *
	        static_cast<uint64_t>(new_meta.geometry.metadata_slot_count) * 2ULL;
	uint64_t metadata_end_sector = (metadata_region_bytes + LP_SECTOR_SIZE - 1ULL) / LP_SECTOR_SIZE;
	uint64_t min_safe_sector = std::max<uint64_t>(new_bdev.first_logical_sector, metadata_end_sector);

	if (min_safe_sector >= max_safe_sector) {
		return fail("Invalid safe sector window inside super");
	}

	size_t observed_non_target = 0;
	bool found_target = false;
	uint64_t target_linear_bytes = 0;
	std::vector<FoxExtentSpan> all_spans;

	for (const auto& p : new_meta.partitions) {
		std::string pname = Fox_Get_Lp_Part_Name(p);
		if (p.num_extents > new_meta.extents.size() ||
		    p.first_extent_index > new_meta.extents.size() - p.num_extents) {
			return fail("Out-of-range extent index on partition " + pname);
		}

		if (pname == target_part_name) {
			if (found_target) {
				return fail("Duplicate target partition entry " + pname);
			}
			found_target = true;
			for (uint32_t i = 0; i < p.num_extents; ++i) {
				const LpMetadataExtent& e = new_meta.extents[p.first_extent_index + i];
				if (e.target_type != LP_TARGET_TYPE_LINEAR || e.target_source != 0 || e.num_sectors == 0) {
					return fail("Non-linear or invalid extent generated on " + pname);
				}
				if (e.target_data > UINT64_MAX - e.num_sectors) {
					return fail("Sector addition overflow on " + pname);
				}
				uint64_t s_start = e.target_data;
				uint64_t s_end = e.target_data + e.num_sectors;
				if (s_start < min_safe_sector || s_end > max_safe_sector) {
					return fail("Target extent [" + std::to_string(s_start) + ", " +
					            std::to_string(s_end) + ") exceeds super safe bounds [" +
					            std::to_string(min_safe_sector) + ", " +
					            std::to_string(max_safe_sector) + "]");
				}
				all_spans.push_back(FoxExtentSpan{s_start, s_end, pname});
				target_linear_bytes += e.num_sectors * LP_SECTOR_SIZE;
			}
		} else {
			++observed_non_target;
			auto it = non_target_snapshot.find(pname);
			if (it == non_target_snapshot.end()) {
				return fail("Unexpected new non-target partition appeared: " + pname);
			}
			const FoxPartitionSnapshot& snap = it->second;
			if (p.attributes != snap.attributes ||
			    p.group_index != snap.group_index ||
			    p.num_extents != snap.extents.size()) {
				return fail("Non-target partition metadata altered on " + pname);
			}
			for (uint32_t i = 0; i < p.num_extents; ++i) {
				const LpMetadataExtent& e = new_meta.extents[p.first_extent_index + i];
				const LpMetadataExtent& se = snap.extents[i];
				if (e.num_sectors != se.num_sectors ||
				    e.target_type != se.target_type ||
				    e.target_data != se.target_data ||
				    e.target_source != se.target_source) {
					return fail("Non-target partition extent modified on " + pname);
				}
				if (e.target_type == LP_TARGET_TYPE_LINEAR) {
					if (e.num_sectors == 0 || e.target_source != 0 ||
					    e.target_data > UINT64_MAX - e.num_sectors) {
						return fail("Invalid existing linear extent on " + pname);
					}
					uint64_t s_start = e.target_data;
					uint64_t s_end = e.target_data + e.num_sectors;
					if (s_start < min_safe_sector || s_end > max_safe_sector) {
						return fail("Existing linear extent out of super bounds on " + pname);
					}
					all_spans.push_back(FoxExtentSpan{s_start, s_end, pname});
				}
			}
		}
	}

	if (!found_target) {
		return fail("Target partition missing from exported metadata: " + target_part_name);
	}
	if (observed_non_target != non_target_snapshot.size()) {
		return fail("Non-target partition count changed during resize");
	}
	if (target_linear_bytes != expected_target_bytes) {
		return fail("Exported target partition size (" + std::to_string(target_linear_bytes) +
		            ") != exact 4KiB-aligned expected size (" + std::to_string(expected_target_bytes) + ")");
	}

	std::sort(all_spans.begin(), all_spans.end(),
	          [](const FoxExtentSpan& a, const FoxExtentSpan& b) {
		          if (a.start_sector != b.start_sector) return a.start_sector < b.start_sector;
		          return a.end_sector < b.end_sector;
	          });

	for (size_t i = 1; i < all_spans.size(); ++i) {
		if (all_spans[i - 1].end_sector > all_spans[i].start_sector) {
			return fail("Sector overlap detected between '" + all_spans[i - 1].owner +
			            "' [" + std::to_string(all_spans[i - 1].start_sector) + ", " +
			            std::to_string(all_spans[i - 1].end_sector) + ") and '" +
			            all_spans[i].owner + "' [" +
			            std::to_string(all_spans[i].start_sector) + ", " +
			            std::to_string(all_spans[i].end_sector) + ")");
		}
	}

	return true;
}

static bool Fox_Verify_Dm_Slave_Is_Super(const std::string& real_dm_path,
                                         const std::string& super_real_path) {
	if (!Fox_Starts_With(real_dm_path, "/dev/block/dm-")) {
		LOGERR("[Super Safety Audit] Remapped path '%s' is not a /dev/block/dm-* node\n",
		       real_dm_path.c_str());
		return false;
	}
	struct stat st_dm;
	if (stat(real_dm_path.c_str(), &st_dm) != 0 || !S_ISBLK(st_dm.st_mode)) {
		LOGERR("[Super Safety Audit] '%s' is not a block special device\n", real_dm_path.c_str());
		return false;
	}

	std::string dm_kname = Fox_Basename(real_dm_path);
	std::string super_kname = Fox_Basename(super_real_path);
	std::string slaves_dir = "/sys/block/" + dm_kname + "/slaves";

	DIR* dir = opendir(slaves_dir.c_str());
	if (!dir) {
		LOGERR("[Super Safety Audit] Unable to open '%s': %s\n", slaves_dir.c_str(), strerror(errno));
		return false;
	}

	int slave_count = 0;
	bool all_match = true;
	struct dirent* ent = nullptr;
	while ((ent = readdir(dir)) != nullptr) {
		if (strcmp(ent->d_name, ".") == 0 || strcmp(ent->d_name, "..") == 0) continue;
		++slave_count;
		if (super_kname != ent->d_name) {
			LOGERR("[Super Safety Audit] Unexpected dm slave '%s' (expected '%s')\n",
			       ent->d_name, super_kname.c_str());
			all_match = false;
		}
	}
	closedir(dir);

	if (slave_count != 1 || !all_match) {
		LOGERR("[Super Safety Audit] dm slave verification failed (count=%d) for '%s'\n",
		       slave_count, real_dm_path.c_str());
		return false;
	}
	return true;
}

static void Fox_Refresh_Symlink(const std::string& target, const std::string& link_path) {
	struct stat lst;
	if (lstat(link_path.c_str(), &lst) == 0) {
		if (S_ISBLK(lst.st_mode) && !S_ISLNK(lst.st_mode)) {
			return;
		}
		unlink(link_path.c_str());
	}
	symlink(target.c_str(), link_path.c_str());
}

static bool Fox_Safe_AutoResize_System_Logical(uint64_t required_bytes,
                                               std::string* out_dm_path,
                                               uint64_t* out_new_size) {
	if (!out_dm_path || !out_new_size || required_bytes == 0) return false;

	std::string slot_suffix = PartitionManager.Get_Active_Slot_Suffix();
	if (slot_suffix.empty()) {
		slot_suffix = android::base::GetProperty("ro.boot.slot_suffix", "");
	}
	if (!slot_suffix.empty() && slot_suffix != "_a" && slot_suffix != "_b") {
		LOGERR("[Super Auto-Resize] Unsupported slot suffix '%s'\n", slot_suffix.c_str());
		return false;
	}

	std::string target_part_name = "system" + slot_suffix;
	uint32_t slot_number = Fox_Slot_Number_For_Suffix(slot_suffix);
	std::string super_part_name = fs_mgr_get_super_partition_name(static_cast<int>(slot_number));
	std::string super_byname = "/dev/block/by-name/" + super_part_name;

	char super_real_buf[PATH_MAX];
	if (!realpath(super_byname.c_str(), super_real_buf)) {
		LOGERR("[Super Auto-Resize] Failed to resolve '%s': %s\n",
		       super_byname.c_str(), strerror(errno));
		return false;
	}
	std::string super_real_path(super_real_buf);
	if (Fox_Starts_With(super_real_path, "/dev/block/dm-")) {
		LOGERR("[Super Auto-Resize] Refusing resize: '%s' resolved to logical dm device '%s'\n",
		       super_byname.c_str(), super_real_path.c_str());
		return false;
	}

	struct stat st_super;
	if (stat(super_real_path.c_str(), &st_super) != 0 || !S_ISBLK(st_super.st_mode)) {
		LOGERR("[Super Auto-Resize] '%s' is not a valid physical block device\n",
		       super_real_path.c_str());
		return false;
	}

	uint64_t super_phys_bytes = TWFunc::IOCTL_Get_Block_Size(super_real_path.c_str());
	if (super_phys_bytes == 0 || (super_phys_bytes % LP_SECTOR_SIZE) != 0) {
		LOGERR("[Super Auto-Resize] Invalid physical super size (%llu bytes)\n",
		       static_cast<unsigned long long>(super_phys_bytes));
		return false;
	}

	android::fs_mgr::PartitionOpener opener;
	auto orig_meta = android::fs_mgr::ReadMetadata(opener, super_real_path, slot_number);
	auto builder = android::fs_mgr::MetadataBuilder::New(opener, super_real_path, slot_number);
	if (!orig_meta || !builder) {
		LOGERR("[Super Auto-Resize] Failed to read LpMetadata from '%s' (slot %u)\n",
		       super_real_path.c_str(), slot_number);
		return false;
	}

	std::map<std::string, FoxPartitionSnapshot> non_target_snapshot;
	bool found_orig_target = false;
	uint64_t old_target_bytes = 0;

	for (const auto& p : orig_meta->partitions) {
		std::string pname = Fox_Get_Lp_Part_Name(p);
		if (pname == target_part_name + "-cow" || pname == "system-cow") {
			LOGERR("[Super Auto-Resize] Active Virtual A/B COW partition '%s' present; refusing resize\n",
			       pname.c_str());
			gui_err("vab_cow_err=Active OTA snapshot detected; finish or cancel OTA before resizing");
			return false;
		}
		if (p.num_extents > orig_meta->extents.size() ||
		    p.first_extent_index > orig_meta->extents.size() - p.num_extents) {
			LOGERR("[Super Auto-Resize] Corrupt extent table in current super metadata\n");
			return false;
		}
		if (pname == target_part_name) {
			found_orig_target = true;
			old_target_bytes = Fox_Get_Lp_Part_Bytes(*orig_meta, p);
		} else {
			FoxPartitionSnapshot snap;
			snap.attributes = p.attributes;
			snap.group_index = p.group_index;
			for (uint32_t i = 0; i < p.num_extents; ++i) {
				snap.extents.push_back(orig_meta->extents[p.first_extent_index + i]);
			}
			non_target_snapshot[pname] = std::move(snap);
		}
	}

	if (!found_orig_target) {
		LOGERR("[Super Auto-Resize] Target logical partition '%s' not found in super\n",
		       target_part_name.c_str());
		return false;
	}

	// Align strictly to logical_block_size (4096 bytes), matching fastbootd & lptools!
	uint64_t lbs = std::max<uint64_t>(builder->logical_block_size(), 4096ULL);
	if ((lbs % LP_SECTOR_SIZE) != 0) {
		if (!Fox_Align_Up_Checked(lbs, LP_SECTOR_SIZE, &lbs)) return false;
	}
	uint64_t aligned_target_bytes = 0;
	if (!Fox_Align_Up_Checked(required_bytes, lbs, &aligned_target_bytes)) {
		LOGERR("[Super Auto-Resize] Requested image size overflow\n");
		return false;
	}

	uint64_t free_pool_bytes = 0;
	for (const auto& region : builder->GetFreeRegions()) {
		if (region.end > region.start) {
			free_pool_bytes += (region.end - region.start) * static_cast<uint64_t>(LP_SECTOR_SIZE);
		}
	}
	uint64_t max_growable_bytes = old_target_bytes + free_pool_bytes;

	const char* action_tag = (aligned_target_bytes > old_target_bytes) ? "Growing" : "Fitting";
	gui_print("[Super Auto-Resize] %s %s to exact 4K image size: %llu B -> %llu B (max_safe=%llu MB)\n",
	          action_tag,
	          target_part_name.c_str(),
	          static_cast<unsigned long long>(old_target_bytes),
	          static_cast<unsigned long long>(aligned_target_bytes),
	          static_cast<unsigned long long>(max_growable_bytes / (1024ULL * 1024ULL)));

	if (aligned_target_bytes > max_growable_bytes) {
		LOGERR("[Super Auto-Resize] Insufficient unallocated space in super: need %llu bytes, max safe without touching other partitions is %llu bytes\n",
		       static_cast<unsigned long long>(aligned_target_bytes),
		       static_cast<unsigned long long>(max_growable_bytes));
		return false;
	}

	android::fs_mgr::Partition* part_ptr = builder->FindPartition(target_part_name);
	if (!part_ptr || !builder->ResizePartition(part_ptr, aligned_target_bytes)) {
		LOGERR("[Super Auto-Resize] MetadataBuilder::ResizePartition(%s, %llu) failed (zero disk changes made)\n",
		       target_part_name.c_str(),
		       static_cast<unsigned long long>(aligned_target_bytes));
		return false;
	}

	auto new_meta = builder->Export();
	if (!new_meta) {
		LOGERR("[Super Auto-Resize] MetadataBuilder::Export() failed (group cap or table limit; zero disk changes made)\n");
		return false;
	}

	std::string audit_err;
	if (!Fox_Audit_Super_Metadata_Safety(*orig_meta, *new_meta, target_part_name,
	                                     non_target_snapshot, super_phys_bytes,
	                                     aligned_target_bytes, &audit_err)) {
		LOGERR("[Super Auto-Resize] Pre-commit safety audit rejected layout (%s) — zero disk changes made\n",
		       audit_err.c_str());
		return false;
	}

	PartitionManager.UnMount_By_Path("/system_root", false);
	PartitionManager.UnMount_By_Path("/system", false);

	if (!android::fs_mgr::DestroyLogicalPartition(target_part_name)) {
		LOGERR("[Super Auto-Resize] DestroyLogicalPartition(%s) failed (device busy; zero metadata changes written)\n",
		       target_part_name.c_str());
		return false;
	}

	auto map_partition = [&](uint32_t meta_slot, std::string* mapped_path) -> bool {
		android::fs_mgr::CreateLogicalPartitionParams params;
		params.block_device = super_real_path;
		params.metadata_slot = meta_slot;
		params.partition_name = target_part_name;
		params.timeout_ms = std::chrono::milliseconds(10000);
		params.force_writable = true;
		return android::fs_mgr::CreateLogicalPartition(params, mapped_path);
	};

	if (!android::fs_mgr::UpdatePartitionTable(opener, super_real_path, *new_meta, slot_number)) {
		LOGERR("[Super Auto-Resize] UpdatePartitionTable failed on slot %u; remapping original layout\n",
		       slot_number);
		std::string dummy_path;
		map_partition(slot_number, &dummy_path);
		return false;
	}

	uint32_t slots_to_sync = std::min<uint32_t>(new_meta->geometry.metadata_slot_count, 2U);
	for (uint32_t s = 0; s < slots_to_sync; ++s) {
		if (s == slot_number) continue;
		if (!android::fs_mgr::UpdatePartitionTable(opener, super_real_path, *new_meta, s)) {
			LOGERR("[Super Auto-Resize] Warning: failed syncing secondary metadata slot %u\n", s);
		}
	}

	std::string dm_path;
	if (!map_partition(slot_number, &dm_path) || dm_path.empty()) {
		LOGERR("[Super Auto-Resize] CreateLogicalPartition(%s) failed; rolling back metadata!\n",
		       target_part_name.c_str());
		android::fs_mgr::UpdatePartitionTable(opener, super_real_path, *orig_meta, slot_number);
		for (uint32_t s = 0; s < slots_to_sync; ++s) {
			if (s != slot_number) {
				android::fs_mgr::UpdatePartitionTable(opener, super_real_path, *orig_meta, s);
			}
		}
		std::string rollback_path;
		map_partition(slot_number, &rollback_path);
		return false;
	}

	for (int retry = 0; retry < 200 && access(dm_path.c_str(), F_OK) != 0; ++retry) {
		usleep(10000);
	}

	char dm_real_buf[PATH_MAX];
	if (!realpath(dm_path.c_str(), dm_real_buf)) {
		LOGERR("[Super Auto-Resize] realpath('%s') failed: %s\n", dm_path.c_str(), strerror(errno));
		return false;
	}
	std::string real_dm_path(dm_real_buf);

	if (!Fox_Verify_Dm_Slave_Is_Super(real_dm_path, super_real_path)) {
		return false;
	}

	uint64_t new_blk_bytes = TWFunc::IOCTL_Get_Block_Size(real_dm_path.c_str());
	if (new_blk_bytes != aligned_target_bytes || new_blk_bytes > super_phys_bytes) {
		LOGERR("[Super Auto-Resize] Kernel BLKGETSIZE64 mismatch on '%s' (%llu bytes, expected %llu)\n",
		       real_dm_path.c_str(),
		       static_cast<unsigned long long>(new_blk_bytes),
		       static_cast<unsigned long long>(aligned_target_bytes));
		return false;
	}

	Fox_Refresh_Symlink(real_dm_path, "/dev/block/mapper/" + target_part_name);
	Fox_Refresh_Symlink(real_dm_path, "/dev/block/mapper/system");
	Fox_Refresh_Symlink(real_dm_path, "/dev/block/by-name/system");
	Fox_Refresh_Symlink(real_dm_path, "/dev/block/bootdevice/by-name/system");

	gui_print("[Super Auto-Resize] Verified %s -> %s (%llu B, exact 4K fit, non-overlapping)\n",
	          target_part_name.c_str(),
	          real_dm_path.c_str(),
	          static_cast<unsigned long long>(new_blk_bytes));

	*out_dm_path = real_dm_path;
	*out_new_size = new_blk_bytes;
	return true;
}

} // namespace
"""


NEW_FLASH_METHODS = r"""bool TWPartition::Flash_Image(PartitionSettings *part_settings) {
	string Restore_File_System, full_filename;

	full_filename = part_settings->Backup_Folder + "/" + Backup_FileName;

	LOGINFO("Image filename is: %s\n", Backup_FileName.c_str());

	if (Backup_Method == BM_FILES) {
		LOGERR("Cannot flash images to file systems\n");
		return false;
	} else if (!Can_Flash_Img) {
		LOGERR("Cannot flash images to partitions %s\n", Display_Name.c_str());
		return false;
	} else {
		if (!Find_Partition_Size()) {
			LOGERR("Unable to find partition size for '%s'\n", Mount_Point.c_str());
			return false;
		}

		uint64_t required_bytes = 0;
		bool detected_sparse = false;
		if (!Fox_Get_Required_Image_Bytes(full_filename,
		                                  (Backup_Method == BM_DD && !part_settings->adbbackup),
		                                  &required_bytes,
		                                  &detected_sparse)) {
			return false;
		}

		uint64_t exact_4k_bytes = required_bytes;
		Fox_Align_Up_Checked(required_bytes, 4096ULL, &exact_4k_bytes);

		unsigned long long image_size = static_cast<unsigned long long>(required_bytes);
		if (Mount_Point == "/system_image" && !part_settings->adbbackup &&
		    required_bytes > 0 && static_cast<unsigned long long>(exact_4k_bytes) != Size) {
			UnMount(false);
			std::string new_dm_path;
			uint64_t new_blk_bytes = 0;
			if (Fox_Safe_AutoResize_System_Logical(required_bytes, &new_dm_path, &new_blk_bytes)) {
				Primary_Block_Device = new_dm_path;
				Actual_Block_Device = new_dm_path;
				Is_Present = true;
				Size = static_cast<unsigned long long>(new_blk_bytes);
				TWPartition* sys_root = PartitionManager.Find_Partition_By_Path("/system_root");
				if (sys_root != NULL && sys_root != this) {
					sys_root->UnMount(false);
					sys_root->Primary_Block_Device = new_dm_path;
					sys_root->Actual_Block_Device = new_dm_path;
					sys_root->Is_Present = true;
					sys_root->Size = static_cast<unsigned long long>(new_blk_bytes);
				}
			} else if (image_size <= Size) {
				LOGERR("[Super Auto-Resize] Exact-fit shrink did not complete; keeping current partition size %llu\n",
				       Size);
			}
		}

		if (image_size > Size) {
			LOGINFO("Size (%llu bytes) of image '%s' is larger than target device '%s' (%llu bytes)\n",
				image_size, Backup_FileName.c_str(), Actual_Block_Device.c_str(), Size);
			gui_err("img_size_err=Size of image is larger than target device");
			return false;
		}
		if (Backup_Method == BM_DD) {
			Find_Actual_Block_Device();
			struct stat st_target;
			if (Actual_Block_Device.empty() ||
			    stat(Actual_Block_Device.c_str(), &st_target) != 0 ||
			    !S_ISBLK(st_target.st_mode)) {
				LOGERR("Refusing image write: target '%s' is not a valid block special device\n",
				       Actual_Block_Device.c_str());
				gui_err("invalid_flash=Invalid flash partition specified.");
				return false;
			}
			unsigned long long live_bdev_size = TWFunc::IOCTL_Get_Block_Size(Actual_Block_Device.c_str());
			if (live_bdev_size == 0 || image_size > live_bdev_size) {
				LOGERR("Refusing image write: required %llu bytes exceeds kernel block size %llu bytes on '%s'\n",
				       image_size, live_bdev_size, Actual_Block_Device.c_str());
				gui_err("img_size_err=Size of image is larger than target device");
				return false;
			}
			bool flash_ok = false;
			if (!part_settings->adbbackup && (detected_sparse || Is_Sparse_Image(full_filename))) {
				flash_ok = Flash_Sparse_Image(full_filename);
			} else {
				flash_ok = Raw_Read_Write(part_settings);
			}
			if (flash_ok && Mount_Point == "/system_image" && !part_settings->adbbackup &&
			    live_bdev_size > image_size) {
				Fox_Relocate_Trailing_Avb_Footer_If_Padded(Actual_Block_Device, required_bytes, live_bdev_size);
			}
			return flash_ok;
		} else if (Backup_Method == BM_FLASH_UTILS) {
			return Flash_Image_FI(full_filename, NULL);
		}
	}

	LOGERR("Unknown flash method for '%s'\n", Mount_Point.c_str());
	return false;
}"""


NEW_FLASH_SPARSE = r"""bool TWPartition::Flash_Sparse_Image(const string& Filename) {
	string Command;

#ifdef TW_ENABLE_BLKDISCARD
	BlkDiscard();
#endif

	gui_msg(Msg("flashing=Flashing {1}...")(Display_Name));

	Command = "simg2img " + Fox_Shell_Single_Quote(Filename) + " " + Fox_Shell_Single_Quote(Actual_Block_Device);
	LOGINFO("Flash command: '%s'\n", Command.c_str());
	int rc = TWFunc::Exec_Cmd(Command);
	if (rc != 0) {
		LOGERR("simg2img failed with exit code %d while flashing '%s' to '%s'\n",
		       rc, Filename.c_str(), Actual_Block_Device.c_str());
		gui_err("img_size_err=Sparse image write failed (simg2img error)");
		return false;
	}
	sync();
	return true;
}"""


def patch_partition_cpp(src: str):
    if MARKER in src:
        return src, 1

    if "#include <sparse_format.h>" not in src:
        return src, 0
    src1 = src.replace("#include <sparse_format.h>", INCLUDES_INJECT, 1)

    flash_img_pat = (
        r"bool\s+TWPartition::Flash_Image\s*\(\s*PartitionSettings\s*\*part_settings\s*\)\s*\{\n"
        r".*?"
        r"\tLOGERR\(\"Unknown flash method for '%s'\\n\",\s*Mount_Point\.c_str\(\)\);\n"
        r"\treturn false;\n"
        r"\}"
    )
    replacement_block = HELPERS_CPP.strip() + "\n\n" + NEW_FLASH_METHODS
    src2, n1 = re.subn(flash_img_pat, lambda _m: replacement_block, src1, count=1, flags=re.DOTALL)
    if n1 != 1:
        return src, 0

    flash_sparse_pat = (
        r"bool\s+TWPartition::Flash_Sparse_Image\s*\(\s*const\s+string&\s*Filename\s*\)\s*\{\n"
        r".*?"
        r"\tTWFunc::Exec_Cmd\(Command\);\n"
        r"\treturn true;\n"
        r"\}"
    )
    src3, n2 = re.subn(flash_sparse_pat, lambda _m: NEW_FLASH_SPARSE, src2, count=1, flags=re.DOTALL)
    if n2 != 1:
        return src, 0

    return src3, 1


def self_test():
    sample = """#include <sparse_format.h>
#include "progresstracking.hpp"

bool TWPartition::Flash_Image(PartitionSettings *part_settings) {
\tstring Restore_File_System, full_filename;

\tfull_filename = part_settings->Backup_Folder + "/" + Backup_FileName;

\tLOGINFO("Image filename is: %s\\n", Backup_FileName.c_str());

\tif (Backup_Method == BM_FILES) {
\t\tLOGERR("Cannot flash images to file systems\\n");
\t\treturn false;
\t} else if (!Can_Flash_Img) {
\t\tLOGERR("Cannot flash images to partitions %s\\n", Display_Name.c_str());
\t\treturn false;
\t} else {
\t\tif (!Find_Partition_Size()) {
\t\t\tLOGERR("Unable to find partition size for '%s'\\n", Mount_Point.c_str());
\t\t\treturn false;
\t\t}
\t\tunsigned long long image_size = TWFunc::Get_File_Size(full_filename);
\t\tif (image_size > Size) {
\t\t\tLOGINFO("Size (%llu bytes) of image '%s' is larger than target device '%s' (%llu bytes)\\n",
\t\t\t\timage_size, Backup_FileName.c_str(), Actual_Block_Device.c_str(), Size);
\t\t\tgui_err("img_size_err=Size of image is larger than target device");
\t\t\treturn false;
\t\t}
\t\tif (Backup_Method == BM_DD) {
\t\t\tif (!part_settings->adbbackup) {
\t\t\t\tif (Is_Sparse_Image(full_filename)) {
\t\t\t\t\treturn Flash_Sparse_Image(full_filename);
\t\t\t\t}
\t\t\t}
\t\t\treturn Raw_Read_Write(part_settings);
\t\t} else if (Backup_Method == BM_FLASH_UTILS) {
\t\t\treturn Flash_Image_FI(full_filename, NULL);
\t\t}
\t}

\tLOGERR("Unknown flash method for '%s'\\n", Mount_Point.c_str());
\treturn false;
}

bool TWPartition::Is_Sparse_Image(const string& Filename) {
\treturn false;
}

bool TWPartition::Flash_Sparse_Image(const string& Filename) {
\tstring Command;

#ifdef TW_ENABLE_BLKDISCARD
\tBlkDiscard();
#endif

\tgui_msg(Msg("flashing=Flashing {1}...")(Display_Name));

\tCommand = "simg2img '" + Filename + "' '" + Actual_Block_Device + "'";
\tLOGINFO("Flash command: '%s'\\n", Command.c_str());
\tTWFunc::Exec_Cmd(Command);
\treturn true;
}
"""
    out, n = patch_partition_cpp(sample)
    assert n == 1, "Self-test failed to match Flash_Image / Flash_Sparse_Image!"
    assert out.count("{") == out.count("}"), "Unbalanced braces in patched partition.cpp!"
    out2, n2 = patch_partition_cpp(out)
    assert n2 == 1 and out2 == out, "Idempotency check failed!"
    print("[OK] patch_super_autoresize.py (R12.0_8 exact-4KiB) self-test passed!")


def main():
    if "--self-test" in sys.argv:
        self_test()
        return

    fox_root = os.environ.get("FOX_ROOT", "")
    branch = os.environ.get("MANIFEST_BRANCH", "12.1")
    assert fox_root, "FOX_ROOT environment variable is empty!"
    fox_src = pathlib.Path(fox_root) / f"fox_{branch}"

    target = fox_src / "bootable/recovery/partition.cpp"
    assert target.is_file(), f"Target partition.cpp not found at {target}!"

    src = target.read_text(encoding="utf-8")
    new_src, n = patch_partition_cpp(src)
    assert n == 1, f"Failed to patch {target} for exact-4KiB /system_image auto-resize!"
    if new_src != src:
        target.write_text(new_src, encoding="utf-8")
    print(f"[OK] Patched {target} with 4-layer exact-4KiB /system_image auto-resize & AVBf alignment")


if __name__ == "__main__":
    main()
