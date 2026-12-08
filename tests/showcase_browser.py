"""Offline showcase acceptance test. Requires Playwright and Chrome."""
import unittest
from pathlib import Path
from playwright.sync_api import sync_playwright

SHOWCASE = Path(__file__).resolve().parents[1] / "docs" / "physical-ai-os-showcase.html"


class ShowcaseTest(unittest.TestCase):
    def test_offline_loop_and_controls(self):
        self.assertTrue(SHOWCASE.is_file(), "Missing showcase")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome")
            page = browser.new_page(viewport={"width": 1280, "height": 720})
            requests, errors = [], []
            page.on("request", lambda request: requests.append(request.url))
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.clock.install()
            page.goto(SHOWCASE.as_uri())
            title = page.locator("article:visible h1")
            movie = page.locator("article:visible video")
            self.assertEqual(movie.count(), 1)
            self.assertTrue(movie.evaluate("v => v.muted && v.loop"))
            self.assertTrue(movie.evaluate("v => v.currentSrc.startsWith('data:video/mp4')"))
            self.assertEqual(movie.get_attribute("data-twin"), "tour")
            self.assertTrue(page.get_by_text("虚构工场 · 预设巡检演示").is_visible())
            first = title.inner_text()
            titles = [first]
            for index in range(8):
                if index == 4:
                    self.assertTrue(page.get_by_text("技能回放示例 · WonderDuck / MuJoCo").is_visible())
                if index == 5:
                    self.assertEqual(movie.get_attribute("data-twin"), "station")
                    self.assertTrue(page.get_by_text("系统回执 · 独立示例").is_visible())
                self.assertTrue(page.get_by_text("仿真演示数据", exact=True).is_visible())
                self.assertTrue(page.evaluate("document.documentElement.scrollHeight <= innerHeight"))
                page.clock.run_for(12000)
                titles.append(title.inner_text())
            self.assertEqual(len(set(titles[:8])), 8)
            self.assertIn("核对仿真任务回执", titles)
            self.assertEqual(titles[-1], first)
            page.get_by_role("button", name="暂停").click()
            self.assertTrue(movie.evaluate("v => v.paused"))
            page.clock.run_for(24000)
            self.assertEqual(title.inner_text(), first)
            page.get_by_role("button", name="下一幕").click()
            self.assertEqual(title.inner_text(), titles[1])
            page.get_by_role("button", name="继续").click()
            page.clock.run_for(12000)
            self.assertEqual(title.inner_text(), titles[2])
            self.assertFalse(errors)
            self.assertFalse([url for url in requests if url.startswith(("http:", "https:"))])
            browser.close()


if __name__ == "__main__":
    unittest.main()
