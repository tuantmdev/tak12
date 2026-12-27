import json
import subprocess
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Tags(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class HomepageCampaignTests(unittest.TestCase):
    def test_homepage_keeps_evergreen_search_positioning_after_campaign_removal(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        tags = Tags(html).tags

        for key, value in [("name", "description"), ("property", "og:description"), ("name", "twitter:description")]:
            meta = next(a for t, a in tags if t == "meta" and a.get(key) == value)
            self.assertIn("mã giảm giá TAK12", meta["content"])
            self.assertIn("mã học bổng", meta["content"])
            self.assertNotIn("20%", meta["content"])
        self.assertIn("<title>TAK12: Đánh Giá Độc Lập &amp; Chọn Chương Trình</title>", html)

    def test_homepage_has_no_expired_campaign_slot_or_ctas(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        for marker in [
            'id="homepage-nsy2627"',
            'data-cta="homepage_nsy2627_pricing"',
            'data-cta="homepage_nsy2627_source"',
            "/tak12-ma-giam-gia/#nsy2627",
            "NSY2627",
            "20/09/2026",
        ]:
            self.assertNotIn(marker, html)

    def test_current_free_assessment_is_coordinated_across_campaign_surfaces(self):
        homepage = (ROOT / "index.html").read_text(encoding="utf-8")
        guide = (ROOT / "tak12-ma-giam-gia" / "index.html").read_text(encoding="utf-8")
        llms = (ROOT / "llms.txt").read_text(encoding="utf-8")
        official_url = "https://tak12.com/info/dgnl-tieng-anh-toan-dau-nam?ref=njg2odn#chon-de-thi"

        self.assertIn('id="homepage-free-assessment"', homepage)
        self.assertIn(
            f'href="{official_url}" target="_blank" rel="sponsored noopener" '
            'data-cta="homepage_free_assessment" data-intent="free_assessment"',
            homepage,
        )
        self.assertIn("Đánh giá năng lực đầu năm miễn phí", homepage)
        self.assertIn('id="dgnl-dau-nam"', guide)
        self.assertIn(
            f'href="{official_url}" target="_blank" rel="sponsored noopener" '
            'data-cta="coupon_guide_free_assessment" data-intent="free_assessment"',
            guide,
        )
        self.assertIn(official_url, llms)
        self.assertNotIn("Back to School", llms, "Keep LLM collateral useful after seasonal wording ages")

    def test_lop6_offer_leads_with_paid_eligibility_not_unconditional_free_claim(self):
        homepage = (ROOT / "index.html").read_text(encoding="utf-8")
        detail = (ROOT / "tak12-on-thi-lop-6" / "index.html").read_text(encoding="utf-8")
        llms = (ROOT / "llms.txt").read_text(encoding="utf-8")

        for content in (homepage, detail, llms):
            self.assertIn("tặng kèm", content.lower())
            self.assertIn("còn hạn PRO", content)
        self.assertNotIn("Khóa luyện đề 3 môn miễn phí năm học 2027-2028", homepage)
        self.assertNotIn("một khóa luyện đề 3 môn **miễn phí**", llms)

    def test_expired_november_combo_offer_is_removed_from_public_surfaces(self):
        homepage = (ROOT / "index.html").read_text(encoding="utf-8")
        guide = (ROOT / "tak12-ma-giam-gia" / "index.html").read_text(encoding="utf-8")
        llms = (ROOT / "llms.txt").read_text(encoding="utf-8")
        official = "https://tak12.com/news/n/2530/tang-toc-cuoi-hki-giam-30-combo-hoc-tot-va-nang-cao-toan-tieng-anh"

        for content in (homepage, guide, llms):
            for marker in (
                "november-combo",
                "homepage_november_combo",
                "coupon_guide_november_combo",
                "11/11 đến 30/11/2026",
                "Giảm trực tiếp 30%",
                official,
            ):
                self.assertNotIn(marker, content)

    def test_active_december_scholarship_is_coordinated_across_campaign_surfaces(self):
        homepage = (ROOT / "index.html").read_text(encoding="utf-8")
        guide = (ROOT / "tak12-ma-giam-gia" / "index.html").read_text(encoding="utf-8")
        llms = (ROOT / "llms.txt").read_text(encoding="utf-8")
        official = "https://tak12.com/news/n/2534/uu-dai-25-goi-hoc-tot-toan-tieng-anh-lop-2-12?ref=njg2odn"
        pricing = "https://tak12.com/info/bang-gia-hoc-tot?ref=njg2odn"

        for content in (homepage, guide, llms):
            self.assertIn("HOCTOT25", content)
            self.assertIn("31/12/2026", content)
            self.assertIn("25%", content)
            self.assertIn(official, content)
        self.assertIn('id="homepage-hoctot25"', homepage)
        self.assertIn(
            'class="campaign-code-card" role="group" '
            'aria-labelledby="homepage-hoctot25-code-label"',
            homepage,
        )
        self.assertIn(
            'class="campaign-code-label" id="homepage-hoctot25-code-label">Mã học bổng</span>',
            homepage,
        )
        self.assertIn("<code>HOCTOT25</code>", homepage)
        self.assertIn(
            f'href="{pricing}" target="_blank" rel="sponsored noopener" '
            'data-cta="homepage_hoctot25_pricing" data-intent="campaign-pricing"',
            homepage,
        )
        self.assertIn('id="hoctot25"', guide)
        self.assertIn(
            f'href="{pricing}" target="_blank" rel="sponsored noopener" '
            'data-cta="coupon_guide_hoctot25_pricing" data-intent="campaign-pricing"',
            guide,
        )
        self.assertIn("## Ưu đãi đang có hiệu lực", llms)

    def test_active_grade10_december_offer_is_coordinated_across_campaign_surfaces(self):
        homepage = (ROOT / "index.html").read_text(encoding="utf-8")
        guide = (ROOT / "tak12-ma-giam-gia" / "index.html").read_text(encoding="utf-8")
        llms = (ROOT / "llms.txt").read_text(encoding="utf-8")
        keyword_map = (ROOT / "docs" / "keyword-map.md").read_text(encoding="utf-8")
        official = (
            "https://tak12.com/news/n/2533/"
            "uu-dai-kep-on-thi-vao-10-giam-ngay-25--tang-them-goi-on-thi-vao-10-mon-anh"
            "?ref=njg2odn"
        )
        pricing = "https://tak12.com/info/bang-gia-vao-10?ref=njg2odn"

        for content in (homepage, guide, llms):
            self.assertIn("V10.25", content)
            self.assertIn("31/12/2026", content)
            self.assertIn("25%", content)
            self.assertIn(official, content)
        self.assertIn('id="homepage-v10-25"', homepage)
        self.assertIn(
            '<h2 class="campaign-title" id="v10-25-title">'
            'Giảm 25% gói Ôn thi vào 10; tặng môn Anh khi mua Toán hoặc Anh chuyên</h2>',
            homepage,
        )
        self.assertIn(
            f'href="{pricing}" target="_blank" rel="sponsored noopener" '
            'data-cta="homepage_v10_25_pricing" data-intent="campaign-pricing"',
            homepage,
        )
        self.assertIn('id="v10-25"', guide)
        self.assertIn(
            f'href="{pricing}" target="_blank" rel="sponsored noopener" '
            'data-cta="coupon_guide_v10_25_pricing" data-intent="campaign-pricing"',
            guide,
        )
        self.assertIn("mã học bổng V10.25", keyword_map)
        self.assertIn("tak12-ma-giam-gia", keyword_map)

    def test_active_thpt_ielts_bundle_is_coordinated_across_campaign_surfaces(self):
        homepage = (ROOT / "index.html").read_text(encoding="utf-8")
        detail = (ROOT / "tak12-on-thi-tot-nghiep-thpt" / "index.html").read_text(encoding="utf-8")
        llms = (ROOT / "llms.txt").read_text(encoding="utf-8")
        keyword_map = (ROOT / "docs" / "keyword-map.md").read_text(encoding="utf-8")
        official = "https://tak12.com/news/n/2540?ref=njg2odn"
        pricing = "https://tak12.com/info/bang-gia-vao-dh?ref=njg2odn"

        for content in (homepage, detail, llms):
            self.assertIn("IELTS Foundation", content)
            self.assertIn("IELTS Test Prep", content)
            self.assertIn("31/12/2026", content)
            self.assertIn(official, content)
        self.assertIn('id="homepage-thpt-ielts-bundle"', homepage)
        bundle = homepage.split('id="homepage-thpt-ielts-bundle"', 1)[1].split('</section>', 1)[0]
        self.assertIn("từ 10/12 đến hết 31/12/2026", bundle)
        heading = "## THPT/ĐGNL + IELTS (10–31/12/2026, giờ Việt Nam)"
        self.assertIn(heading, llms)
        before, dated = llms.split(heading, 1)
        self.assertNotIn(official, before)
        self.assertIn(official, dated.split("## ", 1)[0])
        self.assertIn("Không áp dụng cho giao dịch từ 01/01/2027", dated)
        self.assertIn(
            f'href="{pricing}" target="_blank" rel="sponsored noopener" '
            'data-cta="homepage_thpt_ielts_bundle_pricing" data-intent="thpt-ielts-pricing"',
            homepage,
        )
        self.assertIn('href="/tak12-on-thi-tot-nghiep-thpt/#thpt-ielts-bundle"', homepage)
        self.assertIn('id="thpt-ielts-bundle"', detail)
        self.assertIn(
            f'href="{pricing}" target="_blank" rel="sponsored noopener" '
            'data-cta="thpt_ielts_bundle_pricing" data-intent="thpt-ielts-pricing"',
            detail,
        )
        self.assertIn("THPT/ĐGNL + IELTS", keyword_map)

    def test_december_scholarship_starts_hidden_and_expires_in_vietnam_time(self):
        for relative_path, section_id in [
            ("index.html", "homepage-hoctot25"),
            ("index.html", "homepage-v10-25"),
            ("index.html", "homepage-thpt-ielts-bundle"),
            ("tak12-ma-giam-gia/index.html", "hoctot25"),
            ("tak12-ma-giam-gia/index.html", "v10-25"),
            ("tak12-on-thi-tot-nghiep-thpt/index.html", "thpt-ielts-bundle"),
        ]:
            html = (ROOT / relative_path).read_text(encoding="utf-8")
            tags = Tags(html).tags
            section = next(
                attrs for tag, attrs in tags
                if tag == "section" and attrs.get("id") == section_id
            )
            self.assertIn("hidden", section)
            self.assertIsNone(section["hidden"])
            self.assertIsNone(section["data-dated-offer"])
            self.assertEqual("31/12/2026", section["data-end-date"])

        css = (ROOT / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".lp-prose > .dated-offer-block > h2", css)

        script = (ROOT / "script.js").read_text(encoding="utf-8")
        start = script.index("  var MS_PER_DAY")
        end = script.index("  function initCampaignCarousel", start)
        countdown_source = script[start:end] + "\nthis.__attachCountdown = attachCountdown;"
        harness = f"""
const vm = require('vm');
function runAt(now) {{
  const context = {{
    Date: class extends Date {{ constructor(...args) {{ super(...(args.length ? args : [now])); }} static now() {{ return now; }} static UTC(...args) {{ return Date.UTC(...args); }} }},
    document: {{ addEventListener: function () {{}} }},
    window: {{ addEventListener: function () {{}} }},
    clearTimeout: function () {{}},
    setTimeout: function () {{ return 1; }}
  }};
  vm.createContext(context);
  vm.runInContext({json.dumps(countdown_source)}, context);
  const classes = new Set();
  const offer = {{
    hidden: true,
    getAttribute: name => name === 'data-end-date' ? '31/12/2026' : null,
    querySelector: () => null,
    classList: {{ add: name => classes.add(name), remove: name => classes.delete(name) }}
  }};
  context.__attachCountdown(offer, function () {{}});
  return {{ hidden: offer.hidden, hasHiddenClass: classes.has('hidden') }};
}}
process.stdout.write(JSON.stringify({{
  active: runAt(Date.parse('2026-12-31T16:59:59Z')),
  expired: runAt(Date.parse('2026-12-31T17:00:00Z'))
}}));
"""
        result = subprocess.run(
            ["node", "-e", harness], capture_output=True, text=True, check=True
        )
        states = json.loads(result.stdout)
        self.assertEqual({"hidden": False, "hasHiddenClass": False}, states["active"])
        self.assertEqual({"hidden": True, "hasHiddenClass": True}, states["expired"])


if __name__ == "__main__":
    unittest.main()
