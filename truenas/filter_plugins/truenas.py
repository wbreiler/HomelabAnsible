"""Filters used by the TrueNAS desired-state roles."""


def truenas_is_subset(desired, current):
    """Return whether desired recursively matches the corresponding current keys."""
    if isinstance(desired, dict):
        if not isinstance(current, dict):
            return False
        return all(
            key in current and truenas_is_subset(value, current[key])
            for key, value in desired.items()
        )

    if isinstance(desired, list):
        return isinstance(current, list) and desired == current

    return desired == current


def truenas_find_match(items, match):
    """Return the first object containing all match keys, or an empty object."""
    return next((item for item in items if truenas_is_subset(match, item)), {})


def truenas_dataset_properties(dataset):
    """Flatten TrueNAS dataset property objects to their effective values."""
    result = {}
    for key, value in dataset.items():
        if isinstance(value, dict) and "value" in value:
            result[key] = value["value"]
        else:
            result[key] = value
    return result


def truenas_user_payload(user, groups):
    """Resolve every membership before sending a replacement list."""
    ids = {group["name"]: group["id"] for group in groups}
    if len(ids) != len(groups):
        raise ValueError("Ambiguous group names")
    return dict(user, group=ids[user["group"]], groups=[ids[name] for name in user["groups"]])


def truenas_normalize_user(user, groups):
    """Replace TrueNAS group IDs/objects with stable group names."""
    group_by_id = {group["id"]: group["name"] for group in groups}
    result = dict(user)
    primary = user.get("group")
    if isinstance(primary, dict):
        result["group"] = primary.get("bsdgrp_group")
    result["groups"] = [
        group_by_id[group_id]
        for group_id in user.get("groups", [])
        if group_id in group_by_id
    ]
    return result


def truenas_singleton_schema(singleton, major):
    """Translate the 25.10 inventory fields to the installed middleware schema."""
    if major < 27:
        return singleton
    method = singleton["query_method"]
    desired = dict(singleton["desired"])
    if method == "smb.config" and "enable_smb1" in desired:
        if "minimum_protocol" in desired or type(desired["enable_smb1"]) is not bool:
            raise ValueError("Specify a boolean enable_smb1 or a minimum_protocol")
        desired["minimum_protocol"] = "SMB1" if desired.pop("enable_smb1") else "SMB2"
        return dict(singleton, desired=desired)
    if method == "virt.global.config":
        if "pool" in desired:
            if "preferred_pool" in desired:
                raise ValueError("Specify one container pool")
            desired["preferred_pool"] = desired.pop("pool")
        return dict(singleton, query_method="lxc.config", update_method="lxc.update", desired=desired)
    return singleton


class FilterModule:
    def filters(self):
        return {
            "truenas_singleton_schema": truenas_singleton_schema,
            "truenas_is_subset": truenas_is_subset,
            "truenas_find_match": truenas_find_match,
            "truenas_dataset_properties": truenas_dataset_properties,
            "truenas_user_payload": truenas_user_payload,
            "truenas_normalize_user": truenas_normalize_user,
        }
