import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "filter_plugins"))
from truenas import truenas_singleton_schema, truenas_find_match, truenas_user_payload


class SingletonSchemaTests(unittest.TestCase):
    def test_first_valid_share(self):
        for key in ('name', 'path'):
            match = {key: 'example'}
            first = dict(match, id=1)
            self.assertIs(truenas_find_match([None, {}, first, dict(match, id=2)], match), first)

    def test_memberships_require_complete_resolution(self):
        user = dict(group='primary', groups=['extra'])
        groups = [dict(name='primary', id=1), dict(name='extra', id=2)]
        self.assertEqual(truenas_user_payload(user, groups), dict(group=1, groups=[2]))
        for group in groups:
            with self.assertRaises(KeyError):
                truenas_user_payload(user, [group])


    def test_protocol(self):
        for enabled, protocol in [(True, "SMB1"), (False, "SMB2")]:
            config = {"query_method": "smb.config", "desired": {"enable_smb1": enabled}}
            self.assertIs(truenas_singleton_schema(config, 25), config)
            self.assertEqual(truenas_singleton_schema(config, 27)["desired"], {"minimum_protocol": protocol})
            self.assertEqual(config["desired"], {"enable_smb1": enabled})

    def test_container_settings(self):
        old = {"query_method": "virt.global.config", "update_method": "virt.global.update",
               "desired": {"pool": None, "bridge": None}}
        new = truenas_singleton_schema(old, 27)
        self.assertEqual(new["query_method"], "lxc.config")
        self.assertEqual(new["update_method"], "lxc.update")
        self.assertEqual(new["desired"], {"preferred_pool": None, "bridge": None})

    def test_conflicting_protocol_fails(self):
        with self.assertRaises(ValueError):
            truenas_singleton_schema({"query_method": "smb.config",
                                      "desired": {"enable_smb1": True, "minimum_protocol": "SMB3"}}, 27)


if __name__ == "__main__":
    unittest.main()
