"""2026-11-29: a robot reached through its own SSH connection whose management layer was reinstalled (or given
another device configuration) names another instance. A person's install or preview then runs the connection
check again by itself; any other robot, and a check that fails, are still refused."""
import unittest
from unittest import mock

from brainos import robot_caps


class _Store:
    def __init__(self, robot):
        self.robot = robot

    def get(self, kind, robot_id):
        return dict(self.robot)


class _Platform:
    def __init__(self, robot, fails=False):
        self.store, self.fails, self.checks = _Store(robot), fails, 0

    def connect_robot(self, p):
        self.checks += 1
        if self.fails:
            raise ValueError('设备身份不一致')
        self.store.robot = {**self.store.robot, 'manifest': {'instance_id': 'l2u-01'}, 'capabilities': ['base.navigate_to_place']}


def _fetch(robot):
    if (robot.get('manifest') or {}).get('instance_id') != 'l2u-01':
        raise robot_caps.IdentityChanged(robot_caps.IDENTITY_CHANGED)
    return {'instance_id': 'l2u-01'}


LINKED = {'id': 'robot-1', 'endpoint': 'ssh-forward:robot-1', 'runtime_link': {'port': 8790},
          'manifest': {'instance_id': 'ros2-robot'}, 'capabilities': ['base.navigate_to']}


class ManifestIdentityTests(unittest.TestCase):
    def test_a_linked_robot_with_a_new_identity_is_checked_again_and_read(self):
        # Arrange
        robot, platform = dict(LINKED), _Platform(dict(LINKED))
        # Act
        with mock.patch.object(robot_caps, 'fetch_manifest_v2', _fetch):
            manifest = robot_caps.manifest_for(platform, robot)
        # Assert
        self.assertEqual(manifest['instance_id'], 'l2u-01')
        self.assertEqual(platform.checks, 1)
        self.assertEqual(robot['capabilities'], ['base.navigate_to_place'])      # the caller's copy is current

    def test_a_robot_at_a_typed_address_is_still_refused(self):
        robot = {**LINKED, 'endpoint': 'http://192.0.2.1:8790', 'runtime_link': None}
        platform = _Platform(dict(robot))
        with mock.patch.object(robot_caps, 'fetch_manifest_v2', _fetch), self.assertRaises(robot_caps.IdentityChanged):
            robot_caps.manifest_for(platform, robot)
        self.assertEqual(platform.checks, 0)

    def test_a_check_that_fails_is_refused_with_what_to_do(self):
        robot, platform = dict(LINKED), _Platform(dict(LINKED), fails=True)
        with mock.patch.object(robot_caps, 'fetch_manifest_v2', _fetch), self.assertRaises(robot_caps.IdentityChanged) as raised:
            robot_caps.manifest_for(platform, robot)
        self.assertIn('连接检查', str(raised.exception))


if __name__ == '__main__':
    unittest.main()
