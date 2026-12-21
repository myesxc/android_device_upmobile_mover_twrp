#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <android-base/properties.h>
#define _REALLY_INCLUDE_SYS__SYSTEM_PROPERTIES_H_
#include <sys/_system_properties.h>

using std::string;

void property_override(const string &prop, const string &value)
{
    auto pi = (prop_info *)__system_property_find(prop.c_str());
    if (pi != nullptr)
        __system_property_update(pi, value.c_str(), value.size());
    else
        __system_property_add(prop.c_str(), prop.size(), value.c_str(), value.size());
}

void vendor_load_properties()
{
    const string fingerprint = "Up_Mobile/Mover_Edition_EEA/Mover_Edition:14/UP1A.231005.007/2024505:user/release-keys";
    const string prop_partitions[] = {"", "system.", "vendor.", "odm.", "product.", "system_ext."};

    for (const string &part : prop_partitions)
    {
        property_override(string("ro.product.") + part + string("brand"), "Up_Mobile");
        property_override(string("ro.product.") + part + string("manufacturer"), "Up_Mobile");
        property_override(string("ro.product.") + part + string("name"), "Mover_Edition_EEA");
        property_override(string("ro.product.") + part + string("device"), "Mover_Edition");
        property_override(string("ro.product.") + part + string("model"), "Up_Mobile_Mover_Edition");
    }

    property_override("ro.build.fingerprint", fingerprint);
    property_override("ro.vendor.build.fingerprint", fingerprint);
    property_override("ro.build.id", "UP1A.231005.007");
    property_override("ro.vendor.build.id", "UP1A.231005.007");
    property_override("ro.build.version.release", "12");
    property_override("ro.vendor.build.version.release", "12");
    property_override("ro.build.version.security_patch", "2024-11-05");
    property_override("ro.vendor.build.security_patch", "2024-11-05");
    property_override("ro.bootimage.build.date.utc", "1734419970");
    property_override("ro.build.date.utc", "1734419970");
}
