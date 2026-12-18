"""Fixture for tests/task_group_browser.cjs (issue #108): the one of the duck checks, under the name the
browser runner looks for. Its made-up kits give simulated robots of two brands and models, each with
skills of its own, which is what a mixed line-up needs.

Usage: python3 tests/task_group_browser_fixture.py [config.json]
"""
import duck_browser_fixture

if __name__ == '__main__':
    duck_browser_fixture.main()
