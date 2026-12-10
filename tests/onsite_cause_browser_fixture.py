"""Fixture for tests/onsite_cause_browser.cjs (issue #105): the one of ux01, under the name the browser
runner looks for. The app on a temporary state directory; the script plants its report records in the page.
Usage: python3 tests/onsite_cause_browser_fixture.py [config.json]
"""
import os
import sys

# Runs from any working directory (like ux01_browser_fixture.py): the tests folder on the import path.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ux01_browser_fixture

if __name__ == '__main__':
    ux01_browser_fixture.main()
