"""Execute the generated aggregation SQL on synthetic events, without PostHog."""
import sqlite3
import sys
import unittest
from contextlib import closing
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'monitoring'))
import tak12_monitor as monitor

HOME, GUIDE = '/', '/tak12-ma-giam-gia/'
THPT, SIX = '/tak12-on-thi-tot-nghiep-thpt/', '/tak12-on-thi-lop-6/'
PRICE, TERMS = 'thpt-ielts-pricing', 'thpt-ielts-terms'
AFF, CTA = 'affiliate_cta_click', 'cta_click'
PRE, POST = 'pre_cutover', 'post_cutover'
WINDOW = {'start_utc': '2026-07-16T00:00:00+00:00', 'end_utc': '2027-01-01T00:00:00+00:00'}
LEGACY = [
    (HOME, 'homepage_hoctot25_pricing', 'campaign-pricing', 1),
    (HOME, 'homepage_hoctot25_source', 'verify-offer-terms', 2),
    (HOME, 'homepage_v10_25_pricing', 'campaign-pricing', 3),
    (HOME, 'homepage_v10_25_source', 'verify-offer-terms', 4),
    (HOME, 'homepage_lop6_luyen_de_source', 'verify-offer-terms', 5),
    (GUIDE, 'coupon_guide_hoctot25_pricing', 'campaign-pricing', 6),
    (GUIDE, 'coupon_guide_hoctot25_source', 'verify-offer-terms', 7),
    (GUIDE, 'coupon_guide_v10_25_pricing', 'campaign-pricing', 8),
    (GUIDE, 'coupon_guide_v10_25_source', 'verify-offer-terms', 9),
    (SIX, 'lop6_luyen_de_source', 'verify-offer-terms', 10),
]
BUNDLE = [
    (HOME, 'homepage_thpt_ielts_bundle_pricing', PRICE, 11),
    (HOME, 'homepage_thpt_ielts_bundle_source', TERMS, 13),
    (THPT, 'thpt_ielts_bundle_pricing', PRICE, 17),
    (THPT, 'thpt_ielts_bundle_source', TERMS, 19),
]


class Links(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.pairs = []
        self.feed((ROOT / page.strip('/') / 'index.html').read_text(encoding='utf-8'))

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            link = dict(attrs)
            self.pairs.append((link.get('data-cta'), link.get('data-intent')))


def query(db, sql):
    # Flatten properties so GROUP BY aliases cannot shadow raw SQLite columns.
    sql = sql.replace('properties.', 'raw_').replace('countIf(', 'sum(')
    result = db.execute(sql)
    return {'columns': [col[0] for col in result.description], 'results': result.fetchall()}


def aggregate(events):
    # Only emulate functions used here, with ISO UTC timestamps and string properties.
    with closing(sqlite3.connect(':memory:')) as db:
        db.create_function('if', 3, lambda condition, yes, no: yes if condition else no)
        db.create_function('toDateTime', 2, lambda value, zone: value)
        db.create_function('toString', 1, lambda value: value)
        db.create_function('path', 1, lambda url: urlsplit(url or '').path)
        db.create_function('match', 2, lambda value, pattern: not (value or '').strip())
        db.create_function('multiIf', 7, lambda a, x, b, y, c, z, other:
                           x if a else y if b else z if c else other)
        db.execute('''CREATE TABLE events(timestamp, event, raw_source_page, raw_cta_id,
                      raw_intent, raw_position, raw_destination_url, raw_$pathname, raw_$current_url)''')
        for page, cta, intent, count, event, period in events:
            time = '2026-07-16 17:20:59' if period == PRE else '2026-12-27 12:00:00'
            db.executemany("INSERT INTO events VALUES (?,?,?,?,?,'section','url',NULL,NULL)",
                           [(time, event, page, cta, intent)] * count)
        baseline = query(db, monitor.baseline_query(WINDOW))
        categories = query(db, monitor.cta_id_category_query(WINDOW))
        return monitor.summarize_baseline(baseline), monitor.summarize_cta_id_categories(categories)


def breakdown(report):
    return [(page['source_page'], row['cta_id'], row['intent'], row['total'],
             row['event'], row['schema_period'])
            for page in report['pages'] for row in page['cta_breakdown']]


def buckets(recognized, unknown, absent=0, empty=0):
    return dict(recognized=recognized, nonempty_unrecognized=unknown, absent=absent, empty=empty)


class BundleReportingTests(unittest.TestCase):
    def test_each_link_matches_markup_and_legacy_dimensions_stay_unmapped(self):
        pages = {page: Links(page).pairs for page in (HOME, GUIDE, SIX, THPT)}
        for page, cta, intent, count in LEGACY + BUNDLE:
            with self.subTest(cta=cta):
                self.assertEqual(pages[page].count((cta, intent)), 1)
                report, categories = aggregate([(page, cta, intent, count, AFF, POST)])
                legacy = (page, cta, intent, count) in LEGACY
                pair = (None, None) if legacy else (cta, intent)
                self.assertEqual(breakdown(report), [(page, *pair, count, AFF, POST)])
                self.assertEqual(categories['totals'], buckets(0, count) if legacy else buckets(count, 0))

    def test_original_bundle_events_keep_their_ids_without_relabeling_shared_intents(self):
        events = [(page, cta, 'campaign-pricing' if intent == PRICE else 'verify-offer-terms',
                   count, AFF, POST) for page, cta, intent, count in BUNDLE]
        report, categories = aggregate(events)
        self.assertCountEqual(breakdown(report), [(p, c, None, n, AFF, POST) for p, c, _, n in BUNDLE])
        self.assertEqual(report['unmapped_dimensions'][AFF], {'source_page': 0, 'cta_id': 0, 'intent': 60})
        self.assertEqual(categories['totals'], buckets(60, 0))

    def test_mixed_events_reconcile_pages_periods_breakdowns_and_categories(self):
        controls = [
            (THPT, 'thpt_pricing', 'exam_university', 23, AFF, POST),
            (THPT, 'thpt_pricing', 'unknown-intent', 29, AFF, POST),
            (HOME, 'unknown-id', PRICE, 31, AFF, POST),
            (HOME, 'final_cta', 'free_account', 5, AFF, PRE),
            (HOME, 'quiz_result', 'free_account', 7, CTA, PRE),
            (HOME, None, None, 2, CTA, PRE),
            (HOME, ' ', ' ', 3, CTA, POST),
            (HOME, None, None, 41, '$pageview', POST),
        ]
        report, categories = aggregate([(*row, AFF, POST) for row in LEGACY + BUNDLE] + controls)
        self.assertEqual(report['status'], 'available')
        self.assertEqual(categories['status'], 'available')
        rows = breakdown(report)
        self.assertCountEqual(rows, [(*row, AFF, POST) for row in BUNDLE] + [
            (HOME, None, None, 15, AFF, POST), (GUIDE, None, None, 30, AFF, POST),
            (SIX, None, None, 10, AFF, POST), (THPT, 'thpt_pricing', 'exam_university', 23, AFF, POST),
            (THPT, 'thpt_pricing', None, 29, AFF, POST), (HOME, None, PRICE, 31, AFF, POST),
            (HOME, 'final_cta', 'free_account', 5, AFF, PRE),
            (HOME, 'quiz_result', 'free_account', 7, CTA, PRE),
            (HOME, None, None, 2, CTA, PRE), (HOME, None, None, 3, CTA, POST),
        ])
        ids = {cta for _, cta, _, _ in BUNDLE}
        for intent, expected in [(PRICE, 28), (TERMS, 32)]:
            self.assertEqual(sum(n for _, c, i, n, e, _ in rows if e == AFF and c in ids and i == intent),
                             expected)
        self.assertEqual(sum(n for _, _, i, n, _, _ in rows if i == PRICE), 59)
        metrics = ('pageviews', AFF, CTA)
        pages = {p['source_page']: p for p in report['pages']}
        self.assertEqual({k: tuple(p[m] for m in metrics) for k, p in pages.items()},
                         {HOME: (41, 75, 12), GUIDE: (0, 30, 0), SIX: (0, 10, 0), THPT: (0, 88, 0)})
        periods = {(k, period): tuple(counts[m] for m in metrics)
                   for k, p in pages.items() for period, counts in p['schema_periods'].items()}
        self.assertEqual(periods, {(HOME, PRE): (0, 5, 9), (HOME, POST): (41, 70, 3),
                                   (GUIDE, POST): (0, 30, 0), (SIX, POST): (0, 10, 0),
                                   (THPT, POST): (0, 88, 0)})
        self.assertEqual(report['unmapped_dimensions'][AFF], {'source_page': 0, 'cta_id': 86, 'intent': 84})
        self.assertEqual(report['missing'][AFF], dict.fromkeys(monitor.MISSING_FIELDS, 0))
        self.assertEqual(report['missing'][CTA]['cta_id'], 5)
        self.assertEqual(categories['by_event'], {AFF: buckets(117, 86), CTA: buckets(7, 0, 2, 3)})
        self.assertEqual(categories['schema_periods'], {PRE: buckets(12, 0, 2), POST: buckets(112, 86, 0, 3)})
        self.assertEqual(categories['totals'], buckets(124, 86, 2, 3))
        self.assertEqual(categories['quiz_result']['total'], 7)
        self.assertEqual(categories['total'], 215)
        for event, total in [(AFF, 203), (CTA, 12)]:
            self.assertEqual(sum(p[event] for p in pages.values()), total)
            self.assertEqual(sum(n for _, _, _, n, e, _ in rows if e == event), total)
            self.assertEqual(sum(categories['by_event'][event].values()), total)
