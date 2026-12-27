import json
import re
import subprocess
import unittest
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from xml.etree import ElementTree


ROOT = Path(__file__).resolve().parents[1]
HTML_PAGES = sorted(ROOT.rglob("index.html"))


class ComplianceParser(HTMLParser):
    HIDDEN_CLASSES = {"hidden", "d-none", "invisible"}
    VOID_ELEMENTS = {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "source", "track", "wbr",
    }

    def __init__(self):
        super().__init__()
        self.affiliate_links = []
        self.disclosure_positions = []
        self.json_ld = []
        self.visible_faq_questions = []
        self.visible_faq_answers = []
        self.prose_h2_count = 0
        self.direct_prose_h2_count = 0
        self.dated_offer_prose_h2_count = 0
        self._in_json_ld = False
        self._json_buffer = []
        self._position = 0
        self._stack = []

    @staticmethod
    def _is_affiliate_url(href):
        destination = urlparse(href)
        return (
            destination.scheme in {"http", "https"}
            and "ref" in parse_qs(destination.query)
        )

    @classmethod
    def _element_is_hidden(cls, tag, attrs):
        classes = set((attrs.get("class") or "").lower().split())
        styles = {}
        for declaration in (attrs.get("style") or "").lower().split(";"):
            if ":" in declaration:
                name, value = declaration.split(":", 1)
                styles[name.strip()] = value.replace("!important", "").strip()
        return (
            tag in {"script", "style", "template"}
            or "hidden" in attrs
            or (attrs.get("aria-hidden") or "").strip().lower() == "true"
            or bool(classes & cls.HIDDEN_CLASSES)
            or styles.get("display") == "none"
            or styles.get("visibility") == "hidden"
        )

    @staticmethod
    def _is_clear_disclosure(text):
        normalized = " ".join(text.lower().split())
        return bool(normalized) and any(
            phrase in normalized
            for phrase in ("tiếp thị liên kết", "hoa hồng", "affiliate", "commission")
        )

    def handle_starttag(self, tag, attrs):
        self._position += 1
        attrs = dict(attrs)
        parent_hidden = self._stack[-1]["hidden"] if self._stack else False
        self_hidden = self._element_is_hidden(tag, attrs)
        hidden = parent_hidden or self_hidden
        is_affiliate = tag == "a" and self._is_affiliate_url(attrs.get("href", ""))
        in_body = tag == "body" or any(node["tag"] == "body" for node in self._stack)
        parent = self._stack[-1] if self._stack else None
        node = {
            "tag": tag,
            "attrs": attrs,
            "hidden": hidden,
            "self_hidden": self_hidden,
            "in_body": in_body,
            "is_affiliate": is_affiliate,
            "position": self._position,
            "disclosure_position": None,
            "text": [],
        }
        if tag not in self.VOID_ELEMENTS:
            self._stack.append(node)

        if tag == "h2":
            in_prose = any(
                "lp-prose" in item["attrs"].get("class", "").split()
                for item in self._stack[:-1]
            )
            if in_prose:
                self.prose_h2_count += 1
            if parent and "lp-prose" in parent["attrs"].get("class", "").split():
                self.direct_prose_h2_count += 1
            if (
                parent
                and "dated-offer-block" in parent["attrs"].get("class", "").split()
                and len(self._stack) >= 3
                and "lp-prose" in self._stack[-3]["attrs"].get("class", "").split()
            ):
                self.dated_offer_prose_h2_count += 1

        if is_affiliate:
            self.affiliate_links.append({"attrs": attrs, "position": self._position, "text": node["text"]})

        if tag == "script" and attrs.get("type") == "application/ld+json":
            self._in_json_ld = True
            self._json_buffer = []

    def handle_data(self, data):
        self._position += 1
        if not self._stack or not self._stack[-1]["hidden"]:
            for node in self._stack:
                node["text"].append(data)
            for node in self._stack:
                if (
                    node["disclosure_position"] is None
                    and "data-affiliate-disclosure" in node["attrs"]
                    and node["in_body"]
                    and self._is_clear_disclosure("".join(node["text"]))
                ):
                    node["disclosure_position"] = self._position
        else:
            for index, node in enumerate(self._stack):
                if node["is_affiliate"] and not any(
                    descendant["self_hidden"] for descendant in self._stack[index + 1:]
                ):
                    node["text"].append(data)
        if self._in_json_ld:
            self._json_buffer.append(data)

    def handle_endtag(self, tag):
        self._position += 1
        if tag == "script" and self._in_json_ld:
            self.json_ld.append(json.loads("".join(self._json_buffer)))
            self._in_json_ld = False
        for index in range(len(self._stack) - 1, -1, -1):
            if self._stack[index]["tag"] == tag:
                node = self._stack[index]
                classes = node["attrs"].get("class", "").split()
                text = " ".join("".join(node["text"]).split())
                if (
                    "data-affiliate-disclosure" in node["attrs"]
                    and node["in_body"]
                    and not node["hidden"]
                    and node["disclosure_position"] is not None
                ):
                    self.disclosure_positions.append(node["disclosure_position"])
                if "q-text" in classes and not node["hidden"]:
                    self.visible_faq_questions.append(text)
                if "a-inner" in classes and not node["hidden"]:
                    self.visible_faq_answers.append(text)
                del self._stack[index:]
                break


class AffiliateComplianceTests(unittest.TestCase):
    def parse_page(self, page):
        parser = ComplianceParser()
        parser.feed(page.read_text(encoding="utf-8"))
        return parser

    def test_readme_does_not_publish_unsupported_product_claims(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8").lower()

        for claim in ("ai personalization", "time savings", "progress tracking", "affordability"):
            with self.subTest(claim=claim):
                self.assertNotIn(claim, readme)

    def test_school_support_page_uses_only_retrievable_product_claims(self):
        page = ROOT / "tak12-hoc-tot-toan-tieng-anh" / "index.html"
        html = page.read_text(encoding="utf-8").lower()

        unsupported_claims = (
            "kết nối tri thức",
            "cánh diều",
            "chân trời sáng tạo",
            "luyện tập không giới hạn",
            "phản hồi tức thì",
            "tự nhận diện lỗ hổng kiến thức",
            "gói linh hoạt 1–5 năm",
            "tiến bộ mỗi ngày",
            "cá nhân hóa bằng ai",
            "phù hợp mọi trình độ",
            "bám sát sgk",
            "bám sách giáo khoa",
            "sgk mới",
        )
        for claim in unsupported_claims:
            with self.subTest(claim=claim):
                self.assertNotIn(claim, html)

        self.assertIn("chương trình gdpt 2018", html)
        self.assertIn("https://tak12.com/info/bang-gia-hoc-tot?ref=njg2odn", html)

    def test_affiliate_disclosure_top_banner_is_not_rendered_on_any_page(self):
        self.assertEqual(15, len(HTML_PAGES))
        for page in HTML_PAGES:
            html = page.read_text(encoding="utf-8")
            with self.subTest(page=page.relative_to(ROOT)):
                self.assertNotIn("data-affiliate-disclosure", html)
                self.assertNotIn("affiliate-disclosure", html)

    def test_every_affiliate_link_is_sponsored_and_blank_links_are_noopener(self):
        total_links = 0
        for page in HTML_PAGES:
            parser = self.parse_page(page)
            total_links += len(parser.affiliate_links)
            for link in parser.affiliate_links:
                attrs = link["attrs"]
                rel_tokens = set(attrs.get("rel", "").lower().split())
                with self.subTest(page=page.relative_to(ROOT), href=attrs.get("href")):
                    self.assertIn("sponsored", rel_tokens)
                    if attrs.get("target", "").lower() == "_blank":
                        self.assertIn("noopener", rel_tokens)
        self.assertEqual(99, total_links, "Affiliate-link fixture changed; review all new links")

    def test_affiliate_cta_ids_are_unique_sitewide(self):
        occurrences = {}
        for page in HTML_PAGES:
            parser = self.parse_page(page)
            for link in parser.affiliate_links:
                cta_id = link["attrs"].get("data-cta")
                self.assertTrue(cta_id, f"Missing CTA ID in {page.relative_to(ROOT)}")
                occurrences.setdefault(cta_id, []).append(str(page.relative_to(ROOT)))

        duplicates = {
            cta_id: pages
            for cta_id, pages in occurrences.items()
            if len(pages) > 1
        }
        self.assertEqual({}, duplicates, "CTA IDs must identify one sitewide placement")

    def test_every_affiliate_link_has_unique_cta_id_and_explicit_semantics(self):
        allowed_intents = {
            ("tak12.com", "/"): {"free_account", "start-free-trial", "test-learning-fit", "visit-provider"},
            ("tak12.com", "/info/bang-gia"): {"all_courses", "campaign", "verify-current-price-and-access"},
            ("tak12.com", "/info/bang-gia-chung-chi"): {
                "certification", "certification_flyers", "certification_ket",
                "certification_pet", "certification_toefl_primary",
            },
            ("tak12.com", "/info/bang-gia-hoc-tot"): {"school_support", "campaign", "campaign-pricing"},
            ("tak12.com", "/info/bang-gia-vao-6"): {"exam_grade_6"},
            ("tak12.com", "/news/n/2499/tang-khoa-luyen-de-vao-6-cho-hoc-vien-tak12"): {"verify-offer-terms"},
            ("tak12.com", "/news/n/2525/uu-dai-thang-10-giam-15-toan-bo-goi-tang-azvocab-va-qua-tang-cho-vao-6"): {"verify-offer-terms"},
            ("tak12.com", "/news/n/2530/tang-toc-cuoi-hki-giam-30-combo-hoc-tot-va-nang-cao-toan-tieng-anh"): {"verify-offer-terms"},
            ("tak12.com", "/news/n/2534/uu-dai-25-goi-hoc-tot-toan-tieng-anh-lop-2-12"): {"verify-offer-terms"},
            ("tak12.com", "/news/n/2533/uu-dai-kep-on-thi-vao-10-giam-ngay-25--tang-them-goi-on-thi-vao-10-mon-anh"): {"verify-offer-terms"},
            ("tak12.com", "/info/vao-6-ntt"): {"school_exam_grade_6"},
            ("tak12.com", "/info/vao-6-cau-giay"): {"school_exam_grade_6"},
            ("tak12.com", "/info/vao-6-thanh-xuan"): {"school_exam_grade_6"},
            ("tak12.com", "/info/bang-gia-vao-10"): {"exam_grade_10", "campaign-pricing"},
            ("tak12.com", "/info/bang-gia-vao-dh"): {"exam_university", "thpt-ielts-pricing"},
            ("tak12.com", "/news/n/2540"): {"thpt-ielts-terms"},
            ("tak12.com", "/info/dgnl-tieng-anh-toan-dau-nam"): {"free_assessment"},
            ("tak12.com", "/news/n/2454/thu-thach-45-ngay-thi-dua-he-hoc-chat-nhan-qua-that"): {
                "campaign_summer_challenge"
            },
        }
        for page in HTML_PAGES:
            parser = self.parse_page(page)
            cta_ids = [link["attrs"].get("data-cta") for link in parser.affiliate_links]
            with self.subTest(page=page.relative_to(ROOT), contract="cta IDs"):
                self.assertTrue(all(cta_ids), "Every affiliate link must have a stable CTA ID")
                self.assertEqual(len(cta_ids), len(set(cta_ids)), "CTA IDs must be unique per page")

            for link in parser.affiliate_links:
                attrs = link["attrs"]
                destination = urlparse(attrs["href"])
                intent = attrs.get("data-intent")
                label = " ".join("".join(link["text"]).split()).lower()
                destination_key = ((destination.hostname or "").lower().removeprefix("www."), destination.path)
                with self.subTest(page=page.relative_to(ROOT), cta=attrs.get("data-cta")):
                    self.assertIn(destination_key, allowed_intents, "Unknown destination needs an explicit test rule")
                    self.assertIn(intent, allowed_intents[destination_key])
                    if destination_key[0] == "contuhoc.com":
                        self.assertEqual("campaign_achieve_matific", intent)
                        self.assertIn("ưu đãi", label, "Contuhoc campaign CTA must explicitly describe the offer")
                    elif intent == "visit-provider":
                        self.assertTrue("tak12.com" in label or "truy cập" in label)
                    elif destination.path == "/":
                        self.assertTrue(
                            any(term in label for term in ("free", "miễn phí", "dùng thử", "tài khoản")),
                            "Account destination label must communicate free/trial/account intent",
                        )
                    elif destination.path.startswith("/info/bang-gia") or destination.path.startswith("/info/vao-6-"):
                        self.assertTrue(
                            any(term in label for term in ("đăng ký", "giá", "học phí", "khóa", "dùng thử")),
                            "Pricing destination label must communicate price/course intent",
                        )
                    elif intent == "free_assessment":
                        self.assertIn("đánh giá miễn phí", label)
                    elif intent in {"verify-offer-terms", "thpt-ielts-terms"}:
                        self.assertTrue(any(term in label for term in ("nguồn", "điều kiện")))
                    else:
                        self.assertIn("tham gia", label)

    def test_hidden_or_empty_disclosures_do_not_satisfy_opening_position(self):
        parser = ComplianceParser()
        parser.feed("""
        <body>
          <div hidden><p data-affiliate-disclosure>Tiếp thị liên kết: nhận hoa hồng.</p></div>
          <div aria-hidden="true"><p data-affiliate-disclosure>Tiếp thị liên kết: nhận hoa hồng.</p></div>
          <div class="hidden"><p data-affiliate-disclosure>Tiếp thị liên kết: nhận hoa hồng.</p></div>
          <div style="display: none"><p data-affiliate-disclosure>Tiếp thị liên kết: nhận hoa hồng.</p></div>
          <p style="visibility:hidden" data-affiliate-disclosure>Tiếp thị liên kết: nhận hoa hồng.</p>
          <p data-affiliate-disclosure>   </p>
          <p data-affiliate-disclosure>Thông báo chung không nói về khoản bồi hoàn.</p>
          <p data-affiliate-disclosure>Tiếp thị liên kết: chúng tôi có thể nhận hoa hồng.</p>
          <a href="https://tak12.com/?ref=test">Dùng thử miễn phí</a>
        </body>
        """)
        self.assertEqual(1, len(parser.disclosure_positions))
        self.assertLess(parser.disclosure_positions[0], parser.affiliate_links[0]["position"])

    def test_disclosure_position_is_qualifying_visible_text_not_wrapper_start(self):
        parser = ComplianceParser()
        parser.feed("""
        <body>
          <div data-affiliate-disclosure>
            <a href="https://tak12.com/?ref=test">Dùng thử miễn phí</a>
            <p>Tiếp thị liên kết: chúng tôi có thể nhận hoa hồng.</p>
          </div>
        </body>
        """)
        self.assertEqual(1, len(parser.disclosure_positions))
        self.assertGreater(parser.disclosure_positions[0], parser.affiliate_links[0]["position"])

    def test_hidden_affiliate_descendant_text_cannot_supply_cta_semantics(self):
        parser = ComplianceParser()
        parser.feed("""
        <body>
          <a href="https://tak12.com/info/bang-gia?ref=test">
            Xem ngay<span hidden>Đăng ký khóa học và dùng thử</span>
          </a>
        </body>
        """)
        label = " ".join("".join(parser.affiliate_links[0]["text"]).split()).lower()
        self.assertEqual("xem ngay", label)
        self.assertFalse(any(term in label for term in ("đăng ký", "giá", "học phí", "khóa", "dùng thử")))

    def test_hidden_faq_nodes_and_hidden_descendant_text_are_not_visible_content(self):
        parser = ComplianceParser()
        parser.feed("""
        <body>
          <div class="hidden"><span class="q-text">Hidden question</span></div>
          <div aria-hidden="true"><span class="a-inner">Hidden answer</span></div>
          <span class="q-text">Visible question<span style="display:none"> secret</span></span>
          <span class="a-inner">Visible answer<span hidden> secret</span></span>
        </body>
        """)
        self.assertEqual(["Visible question"], parser.visible_faq_questions)
        self.assertEqual(["Visible answer"], parser.visible_faq_answers)

    def test_sitemap_json_ld_faq_and_heading_contracts_cover_all_pages(self):
        sitemap = ElementTree.parse(ROOT / "sitemap.xml")
        namespace = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        urls: list[str] = [
            item.text
            for item in sitemap.findall("sm:url/sm:loc", namespace)
            if item.text is not None
        ]
        sitemap_pages = {
            ROOT / (urlparse(url).path.strip("/") or ".") / "index.html"
            for url in urls
        }
        sitemap_pages = {ROOT / "index.html" if path == ROOT / "index.html" else path for path in sitemap_pages}
        self.assertEqual(set(HTML_PAGES), sitemap_pages)

        def normalize(value):
            return " ".join(unescape(re.sub(r"<[^>]+>", " ", value)).split())

        styles = (ROOT / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".lp-prose > h2", styles)
        self.assertIn(".lp-prose > .dated-offer-block > h2", styles)
        self.assertIn(".lp-prose > h2:first-child", styles)
        for page in HTML_PAGES:
            parser = self.parse_page(page)
            faq_schemas = [item for item in parser.json_ld if item.get("@type") == "FAQPage"]
            with self.subTest(page=page.relative_to(ROOT)):
                self.assertEqual(1, len(faq_schemas))
                self.assertEqual(
                    parser.prose_h2_count,
                    parser.direct_prose_h2_count + parser.dated_offer_prose_h2_count,
                )
                if page != ROOT / "index.html":
                    self.assertGreater(parser.prose_h2_count, 0)
                visible_faq = [
                    (normalize(question), normalize(answer))
                    for question, answer in zip(
                        parser.visible_faq_questions,
                        parser.visible_faq_answers,
                        strict=True,
                    )
                ]
                schema_faq = [
                    (
                        normalize(item["name"]),
                        normalize(item["acceptedAnswer"]["text"]),
                    )
                    for item in faq_schemas[0]["mainEntity"]
                ]
                self.assertEqual(visible_faq, schema_faq)

    def test_pages_do_not_publish_unsupported_partnership_or_testimonial_claims(self):
        forbidden_claims = (
            "đối tác liên kết chính thức",
            "nguyễn thị mai",
            "trần hoàng",
            "lê phương",
            "tăng 15 điểm toefl",
        )
        for page in HTML_PAGES:
            html = page.read_text(encoding="utf-8").lower()
            for claim in forbidden_claims:
                with self.subTest(page=page.relative_to(ROOT), claim=claim):
                    self.assertNotIn(claim, html)

    def test_lop6_faq_uses_a_fit_check_instead_of_an_unsupported_effectiveness_claim(self):
        html = (ROOT / "tak12-on-thi-lop-6" / "index.html").read_text(encoding="utf-8").lower()
        self.assertNotIn("có. tak12 chia nhỏ bài học", html)
        self.assertNotIn("giúp trẻ duy trì hứng thú và tiến bộ", html)
        self.assertIn("hiệu quả phụ thuộc", html)
        self.assertIn("phụ huynh nên cho con dùng thử một bài", html)

    def test_homepage_does_not_publish_unverified_fixed_access_durations(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        for unsupported_claim in ("Trọn bộ 1–5 năm", "Gói 1–5 năm"):
            with self.subTest(claim=unsupported_claim):
                self.assertNotIn(unsupported_claim, html)

    def test_homepage_does_not_publish_unverified_usage_or_satisfaction_statistics(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        for unsupported_statistic in (
            "500K+",
            "98%",
            "60+",
            "6M+",
            "Giờ học mỗi tháng",
            "Khách hàng xác nhận hài lòng",
            "Lượt câu hỏi được làm mỗi tháng",
        ):
            with self.subTest(unsupported_statistic=unsupported_statistic):
                self.assertNotIn(unsupported_statistic, html)

    def test_thpt_free_account_banner_has_actionable_affiliate_cta(self):
        html = (ROOT / "tak12-on-thi-tot-nghiep-thpt" / "index.html").read_text(encoding="utf-8")
        banner = re.search(r'<div class="top-banner">(.*?)</div>', html, re.S)
        self.assertIsNotNone(banner)

        parser = ComplianceParser()
        parser.feed(banner.group(1) if banner else "")
        self.assertEqual(1, len(parser.affiliate_links))
        link = parser.affiliate_links[0]
        attrs = link["attrs"]
        self.assertEqual("https://tak12.com/?ref=njg2odn", attrs.get("href"))
        self.assertEqual("thpt_top_banner_free_account", attrs.get("data-cta"))
        self.assertEqual("free_account", attrs.get("data-intent"))
        self.assertEqual("_blank", attrs.get("target"))
        self.assertEqual({"sponsored", "noopener"}, set(attrs.get("rel", "").split()))
        label = " ".join("".join(link["text"]).lower().split())
        self.assertIn("dùng thử", label)
        self.assertIn("miễn phí", label)

    def test_thpt_page_removes_expired_prices_but_keeps_current_price_route(self):
        html = (ROOT / "tak12-on-thi-tot-nghiep-thpt" / "index.html").read_text(encoding="utf-8")
        self.assertIn("https://tak12.com/info/bang-gia-vao-dh?ref=njg2odn", html)
        self.assertNotIn('"priceValidUntil"', html)
        self.assertNotRegex(
            html,
            r"(?:590|670|690|830|990|1\.150)\.000(?:₫|đ)|\"price\"\s*:\s*\"590000\"",
        )

    def test_thpt_search_metadata_does_not_target_the_completed_2026_exam(self):
        html = (ROOT / "tak12-on-thi-tot-nghiep-thpt" / "index.html").read_text(encoding="utf-8")
        patterns = (
            r"<title>(.*?)</title>",
            r'<meta name="description" content="([^"]+)">',
            r'<meta property="og:title" content="([^"]+)">',
            r'<meta property="og:description" content="([^"]+)">',
        )
        for pattern in patterns:
            with self.subTest(pattern=pattern):
                match = re.search(pattern, html, re.S)
                self.assertIsNotNone(match)
                if match:
                    self.assertNotIn("2026", match.group(1))

    def test_course_pages_remove_unverified_prices_but_keep_referral_pricing_routes(self):
        pages = {
            "tak12-on-thi-lop-6": "/info/bang-gia-vao-6?ref=njg2odn",
            "tak12-on-thi-lop-10-ha-noi": "/info/bang-gia-vao-10?ref=njg2odn",
            "tak12-luyen-thi-ielts": "/info/bang-gia-chung-chi?ref=njg2odn",
            "tak12-cambridge-ket-pet-flyers": "/info/bang-gia-chung-chi?ref=njg2odn",
            "tak12-hoc-tot-toan-tieng-anh": "/info/bang-gia-hoc-tot?ref=njg2odn",
        }
        unverified_price_pattern = (
            r"(?:600|750|850|890|940|1\.090)\.000(?:₫|đ)|"
            r'"price"\s*:\s*"(?:600000|750000|890000|940000)"|'
            r'"priceValidUntil"'
        )
        for slug, pricing_path in pages.items():
            with self.subTest(page=slug):
                html = (ROOT / slug / "index.html").read_text(encoding="utf-8")
                self.assertIn(pricing_path, html)
                self.assertNotRegex(html, unverified_price_pattern)

    def test_no_page_claims_registration_needs_no_payment_card(self):
        for page in HTML_PAGES:
            html = page.read_text(encoding="utf-8").lower()
            with self.subTest(page=page.relative_to(ROOT)):
                self.assertNotIn("không cần thẻ thanh toán", html)

    def test_homepage_does_not_publish_unverified_free_pro_or_payment_details(self):
        homepage = (ROOT / "index.html").read_text(encoding="utf-8").lower()
        unsupported_claims = (
            "10 câu/ngày",
            "100 câu/chương trình",
            "không cần thẻ thanh toán",
            "luyện không giới hạn",
            "xem giải thích đáp án chi tiết",
            "tải pdf các đề",
            "hỗ trợ thanh toán qua thẻ ngân hàng",
        )
        for claim in unsupported_claims:
            with self.subTest(claim=claim):
                self.assertNotIn(claim, homepage)
        self.assertIn("https://tak12.com/?ref=njg2odn", homepage)
        self.assertIn("https://tak12.com/info/bang-gia?ref=njg2odn", homepage)

    def test_free_vs_pro_page_and_llms_do_not_publish_unverified_access_or_payment_claims(self):
        documents = {
            "free-vs-pro page": (ROOT / "tak12-ma-giam-gia" / "index.html").read_text(encoding="utf-8"),
            "llms.txt": (ROOT / "llms.txt").read_text(encoding="utf-8"),
        }
        unsupported_claims = (
            "10 câu/ngày",
            "100 câu/chương trình",
            "không xem được giải thích đáp án chi tiết",
            "không tải PDF",
            "không giới hạn số câu",
            "không cần thẻ thanh toán",
            "nâng cấp lên PRO bất cứ lúc nào",
        )
        for document_name, document in documents.items():
            for claim in unsupported_claims:
                with self.subTest(document=document_name, claim=claim):
                    self.assertNotIn(claim.lower(), document.lower())

        page = documents["free-vs-pro page"]
        self.assertIn("https://tak12.com/?ref=njg2odn", page)
        self.assertIn("https://tak12.com/info/bang-gia?ref=njg2odn", page)

    def test_offer_page_omits_unverified_back_to_school_gifts(self):
        page = (ROOT / "tak12-ma-giam-gia" / "index.html").read_text(encoding="utf-8")
        normalized_page = page.lower()

        for claim in ("05/09 đến 20/09/2026",):
            with self.subTest(claim=claim):
                self.assertNotIn(claim, normalized_page)

        self.assertIn('href="https://tak12.com/?ref=njg2odn"', page)
        self.assertIn('href="https://tak12.com/info/bang-gia?ref=njg2odn"', page)
        self.assertIn('data-cta="coupon_hero_cta"', page)
        self.assertIn('data-intent="free_account"', page)
        self.assertIn('rel="sponsored noopener"', page)

    def test_every_page_metadata_identifies_the_independent_publisher(self):
        for page in HTML_PAGES:
            html = page.read_text(encoding="utf-8").lower()
            with self.subTest(page=page.relative_to(ROOT)):
                self.assertNotIn('meta name="author" content="tak12 education"', html)
                self.assertNotIn('property="og:site_name" content="tak12 education"', html)
                self.assertRegex(
                    html,
                    r'property="og:site_name" content="[^"]*(?:độc lập|independent)[^"]*"',
                )

    def test_course_schema_does_not_publish_unverified_workload_duration(self):
        def objects(value):
            if isinstance(value, dict):
                yield value
                for child in value.values():
                    yield from objects(child)
            elif isinstance(value, list):
                for child in value:
                    yield from objects(child)

        for page in HTML_PAGES:
            parser = self.parse_page(page)
            for schema in parser.json_ld:
                for item in objects(schema):
                    with self.subTest(page=page.relative_to(ROOT), schema_type=item.get("@type")):
                        self.assertNotIn("courseWorkload", item)

    def test_homepage_metadata_identifies_an_independent_information_site(self):
        parser = self.parse_page(ROOT / "index.html")
        homepage = (ROOT / "index.html").read_text(encoding="utf-8").lower()
        identity_schema = next(
            item for item in parser.json_ld if item.get("@id") == "https://tak-12.com/#website"
        )

        self.assertIn('meta name="author" content="tak12 courses — trang thông tin độc lập"', homepage)
        self.assertIn('property="og:site_name" content="tak12 courses — thông tin độc lập"', homepage)
        self.assertEqual("TAK12 Courses — Trang thông tin độc lập", identity_schema["name"])
        self.assertEqual("WebSite", identity_schema["@type"])
        self.assertEqual("https://tak-12.com/", identity_schema["url"])
        self.assertIn("độc lập", identity_schema["description"].lower())
        self.assertNotIn("EducationalOrganization", homepage)
        self.assertNotIn("#organization", homepage)
        self.assertNotIn('"logo":', homepage)

    def test_homepage_social_metadata_does_not_claim_the_providers_social_identity(self):
        homepage = (ROOT / "index.html").read_text(encoding="utf-8").lower()

        self.assertNotIn('name="twitter:site" content="@tak12education"', homepage)
        self.assertNotIn('name="twitter:creator" content="@tak12education"', homepage)

    def test_llms_identifies_the_site_as_an_independent_affiliate_page(self):
        llms = (ROOT / "llms.txt").read_text(encoding="utf-8").lower()
        self.assertNotIn("trang giới thiệu chính thức", llms)
        self.assertIn("trang thông tin độc lập", llms)
        self.assertIn("đối tác liên kết", llms)

    def test_llms_routes_readers_to_official_pricing_without_unverified_price_floors(self):
        llms = (ROOT / "llms.txt").read_text(encoding="utf-8").lower()
        self.assertNotRegex(llms, r"\btừ\s+(?:940|890|600)\.000₫")
        for pricing_path in (
            "/info/bang-gia-vao-10?ref=njg2odn",
            "/info/bang-gia-chung-chi?ref=njg2odn",
            "/info/bang-gia-hoc-tot?ref=njg2odn",
        ):
            with self.subTest(pricing_path=pricing_path):
                self.assertIn(pricing_path, llms)

    def test_readme_does_not_promote_an_unverified_discount_campaign(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8").lower()
        self.assertIn("independent affiliate", readme)
        self.assertNotRegex(
            readme,
            r"\b(?:dsmanhtuan|coupon|promo(?:tion| code)?|discount)\b|"
            r"\b(?:10\s*%\s*off|giảm\s*\d+\s*%)\b",
        )

    def test_readme_matches_current_price_safe_schema_and_content(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("highlighted courses with tags, highlights, and pricing", readme)
        self.assertNotIn("EducationalOrganization", readme)
        self.assertNotIn("offer catalog", readme.lower())
        self.assertNotIn("Course offerings with pricing information", readme)
        self.assertIn("WebSite schema for the independent publisher", readme)
        self.assertIn("current provider pricing routes", readme)

    def test_home_navigation_labels_the_independent_evaluation_guide(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="#testimonials-section">Cách Đánh Giá</a>', html)
        self.assertNotIn('href="#testimonials-section">Đánh Giá</a>', html)

    def test_dynamic_quiz_cta_updates_intent_with_its_destination(self):
        script = (ROOT / "script.js").read_text(encoding="utf-8")
        quiz_urls = {
            "https://tak12.com/info/bang-gia-chung-chi?ref=njg2odn": "certification",
            "https://tak12.com/info/bang-gia-vao-6?ref=njg2odn": "exam_grade_6",
            "https://tak12.com/info/bang-gia-vao-10?ref=njg2odn": "exam_grade_10",
            "https://tak12.com/info/bang-gia-vao-dh?ref=njg2odn": "exam_university",
            "https://tak12.com/info/bang-gia-hoc-tot?ref=njg2odn": "school_support",
        }
        export = "\n  globalThis.__getAffiliateIntent = getAffiliateIntent;\n"
        instrumented = script.rsplit("})();", 1)[0] + export + "})();"
        harness = f"""
const vm = require('vm');
const context = {{ document: {{ addEventListener: function () {{}} }} }};
context.globalThis = context;
vm.createContext(context);
vm.runInContext({json.dumps(instrumented)}, context);
const urls = {json.dumps(list(quiz_urls))};
process.stdout.write(JSON.stringify(urls.map(url => context.__getAffiliateIntent(url))));
"""
        result = subprocess.run(
            ["node", "-e", harness], capture_output=True, text=True, check=True
        )
        self.assertEqual(list(quiz_urls.values()), json.loads(result.stdout))
        self.assertIn("resLink.href = r.url", script)
        self.assertIn("resLink.setAttribute('data-intent', getAffiliateIntent(r.url))", script)


if __name__ == "__main__":
    unittest.main()
