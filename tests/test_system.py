"""独立临时数据库中的HTTP集成测试，不修改演示数据库。"""

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import server
from classifier import LABELS, evaluate


class SystemTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.original_database = server.DB
        server.DB = Path(cls.temporary.name) / 'test.db'
        server.init_db()
        cls.http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        cls.thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.http.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.thread.join()
        server.DB = cls.original_database
        cls.temporary.cleanup()

    def api(self, path, data=None):
        body = None if data is None else json.dumps(data, ensure_ascii=False).encode()
        request = urllib.request.Request(self.base + path, data=body,
                                         headers={'Content-Type': 'application/json'})
        try:
            response = urllib.request.urlopen(request)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            content = response.read()
            if 'application/json' in response.headers.get('Content-Type', ''):
                content = json.loads(content)
            return response.status, content

    def test_home(self):
        self.assertIn('青禾预算助手', self.api('/')[1].decode('utf-8'))

    def test_health(self):
        self.assertEqual(self.api('/api/health')[1]['status'], 'ok')

    def test_seed_is_idempotent(self):
        before = len(self.api('/api/dashboard')[1]['transactions'])
        server.init_db()
        self.assertEqual(len(self.api('/api/dashboard')[1]['transactions']), before)

    def test_budget_categories(self):
        self.assertEqual(set(self.api('/api/dashboard')[1]['budgets']), set(LABELS))

    def test_goal(self):
        self.assertGreater(self.api('/api/dashboard')[1]['goal']['target'], 0)

    def test_disclaimer(self):
        self.assertIn('模拟数据', self.api('/api/dashboard')[1]['disclaimer'])

    def test_unknown_text_requires_review(self):
        result = self.api('/api/classify', {'description': 'zzqvvxx'})[1]
        self.assertTrue(result['needs_review'])
        self.assertEqual(result['known_token_count'], 0)
        self.assertLess(result['confidence'], 0.45)

    def test_prediction_contract(self):
        result = self.api('/api/classify', {'description': '咖啡店美式咖啡'})[1]
        self.assertEqual(result['category'], '餐饮')
        self.assertTrue(0 <= result['confidence'] <= 1)
        self.assertTrue(result['keywords'])

    def test_evaluation_is_reproducible(self):
        self.assertEqual(evaluate(), evaluate())
        self.assertEqual(evaluate()['test_size'], 12)

    def test_create_persists_and_manual_review(self):
        status, result = self.api('/api/transactions', {'description': '学习用品模拟消费',
                                                        'amount': 21.34, 'category': '学习'})
        self.assertEqual(status, 201)
        self.assertTrue(result['needs_review'])
        connection = server.connect()
        stored = connection.execute('SELECT * FROM transactions WHERE id=?', (result['id'],)).fetchone()
        connection.close()
        self.assertEqual(stored['amount'], 21.34)
        self.assertEqual(stored['category'], '学习')
        self.assertEqual(self.api(f"/api/transactions/{result['id']}/category", {'category': '购物'})[0], 200)
        stored = next(row for row in self.api('/api/dashboard')[1]['transactions'] if row['id'] == result['id'])
        self.assertEqual(stored['category'], '购物')
        self.assertEqual(stored['needs_review'], 0)

    def test_budget_update_and_zero_limit(self):
        self.assertEqual(self.api('/api/budgets', {'category': '餐饮', 'monthly_limit': 0})[0], 200)
        result = self.api('/api/dashboard')[1]['budgets']['餐饮']
        self.assertEqual(result['limit'], 0)
        self.assertTrue(result['over_budget'])

    def test_goal_update(self):
        status, _ = self.api('/api/goal', {'name': '图书储蓄', 'target': 500,
                                          'saved': 100, 'due_month': '2027-07'})
        self.assertEqual(status, 200)
        self.assertEqual(self.api('/api/dashboard')[1]['goal']['saved'], 100)

    def test_recent_limit_does_not_truncate_monthly_total(self):
        connection = server.connect()
        before = self.api('/api/dashboard')[1]['monthly_total']
        with connection:
            for index in range(35):
                connection.execute('INSERT INTO transactions(description,amount,category,ai_category,'
                                   'confidence,needs_review,created_at) VALUES(?,?,?,?,?,?,?)',
                                   (f'批量模拟{index}', 1, '餐饮', '餐饮', 0.5, 1, server.now()))
        connection.close()
        result = self.api('/api/dashboard')[1]
        self.assertEqual(len(result['transactions']), 30)
        self.assertAlmostEqual(result['monthly_total'], before + 35)
        self.assertGreaterEqual(result['review_count'], 35)

    def test_old_month_excluded(self):
        before = self.api('/api/dashboard')[1]['monthly_total']
        connection = server.connect()
        with connection:
            connection.execute('INSERT INTO transactions(description,amount,category,ai_category,'
                               'confidence,needs_review,created_at) VALUES(?,?,?,?,?,?,?)',
                               ('历史月模拟记录', 500, '餐饮', '餐饮', .5, 0, '2000-01-01 12:00:00'))
        connection.close()
        self.assertEqual(self.api('/api/dashboard')[1]['monthly_total'], before)

    def test_request_too_large(self):
        request = urllib.request.Request(self.base + '/api/classify', data=b' ' * 10001)
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request)
        self.assertEqual(caught.exception.code, 413)

    def test_history_pagination_and_pending_filter(self):
        connection = server.connect()
        with connection:
            for index in range(35):
                connection.execute('INSERT INTO transactions(description,amount,category,ai_category,'
                                   'confidence,needs_review,created_at) VALUES(?,?,?,?,?,?,?)',
                                   (f'分页模拟{index}', 1, '学习', '学习', .5, 1, server.now()))
        connection.close()
        first = self.api('/api/dashboard?review=1')[1]
        second = self.api('/api/dashboard?review=1&page=2')[1]
        self.assertEqual(len(first['transactions']), 30)
        self.assertTrue(second['transactions'])
        self.assertTrue(all(row['needs_review'] for row in first['transactions'] + second['transactions']))
        self.assertFalse(set(row['id'] for row in first['transactions']) &
                         set(row['id'] for row in second['transactions']))
        self.assertEqual(first['monthly_total'], second['monthly_total'])

    def test_page_out_of_range_clamped(self):
        result = self.api('/api/dashboard?page=999999')[1]
        self.assertEqual(result['page'], result['page_count'])

    def test_invalid_page_rejected(self):
        for value in ['0', '-1', 'word']:
            self.assertEqual(self.api('/api/dashboard?page=' + value)[0], 400)

    def test_malformed_json(self):
        request = urllib.request.Request(self.base + '/api/classify', data=b'{')
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request)
        self.assertEqual(caught.exception.code, 400)


# 每组无副作用的HTTP输入测试有独立名称，测试报告逐条记录。
CASES = [
    ('empty_description', '/api/classify', {'description': ''}, 400),
    ('long_description', '/api/classify', {'description': 'x' * 121}, 400),
    ('description_null', '/api/classify', {'description': None}, 400),
    ('description_array', '/api/classify', {'description': []}, 400),
    ('description_at_limit', '/api/classify', {'description': 'x' * 120}, 200),
    ('whitespace_description', '/api/classify', {'description': '   '}, 400),
    ('body_array', '/api/classify', [], 400),
    ('invalid_amount', '/api/transactions', {'description': '午餐', 'amount': 'abc'}, 400),
    ('zero_amount', '/api/transactions', {'description': '午餐', 'amount': 0}, 400),
    ('negative_amount', '/api/transactions', {'description': '午餐', 'amount': -1}, 400),
    ('tiny_amount', '/api/transactions', {'description': '午餐', 'amount': .001}, 400),
    ('excess_precision', '/api/transactions', {'description': '午餐', 'amount': 1.234}, 400),
    ('large_amount', '/api/transactions', {'description': '午餐', 'amount': 1000001}, 400),
    ('null_amount', '/api/transactions', {'description': '午餐', 'amount': None}, 400),
    ('bool_amount', '/api/transactions', {'description': '午餐', 'amount': True}, 400),
    ('nan_amount', '/api/transactions', {'description': '午餐', 'amount': 'NaN'}, 400),
    ('infinite_amount', '/api/transactions', {'description': '午餐', 'amount': 'Infinity'}, 400),
    ('invalid_category', '/api/transactions', {'description': '午餐', 'amount': 1, 'category': '其他'}, 400),
    ('minimum_amount', '/api/transactions', {'description': '模拟边界', 'amount': .01}, 201),
    ('maximum_amount', '/api/transactions', {'description': '模拟边界', 'amount': 1000000}, 201),
    ('review_missing_record', '/api/transactions/999999/category', {'category': '餐饮'}, 404),
    ('review_invalid_category', '/api/transactions/1/category', {'category': '其他'}, 400),
    ('review_invalid_id', '/api/transactions/a/category', {'category': '餐饮'}, 404),
    ('budget_negative', '/api/budgets', {'category': '餐饮', 'monthly_limit': -1}, 400),
    ('budget_invalid_category', '/api/budgets', {'category': '其他', 'monthly_limit': 500}, 400),
    ('goal_exceeds_target', '/api/goal', {'name': '目标', 'target': 10, 'saved': 20, 'due_month': '2027-06'}, 400),
    ('goal_invalid_month', '/api/goal', {'name': '目标', 'target': 100, 'saved': 20, 'due_month': '2027-13'}, 400),
    ('goal_zero_target', '/api/goal', {'name': '目标', 'target': 0, 'saved': 0, 'due_month': '2027-06'}, 400),
    ('source_hidden', '/server.py', None, 404),
    ('database_hidden', '/data/budget_buddy.db', None, 404),
    ('traversal_blocked', '/static/../server.py', None, 404),
    ('missing_route', '/api/nope', None, 404),
]


def make_case(path, payload, expected):
    def check(self):
        self.assertEqual(self.api(path, payload)[0], expected)
    return check


for case_name, case_path, case_payload, expected_status in CASES:
    setattr(SystemTests, 'test_' + case_name, make_case(case_path, case_payload, expected_status))


if __name__ == '__main__':
    unittest.main(verbosity=2)
