"""本机预算教育原型，使用模拟数据，无真实资金接口。"""

import argparse
import datetime
import json
import mimetypes
import re
import sqlite3
import urllib.parse
from decimal import Decimal, InvalidOperation
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from classifier import LABELS, NaiveBayes, load_data, split_data

ROOT = Path(__file__).parent
DB = ROOT / 'data' / 'budget_buddy.db'
STATIC = (ROOT / 'static').resolve()
MODEL = NaiveBayes().fit(split_data(load_data())[0])


def connect():
    connection = sqlite3.connect(DB, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys=ON')
    return connection


def now():
    return datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def init_db(reset=False):
    if reset and DB.exists():
        DB.unlink()
    connection = connect()
    with connection:
        connection.executescript((ROOT / 'data' / 'schema.sql').read_text(encoding='utf-8'))
        connection.executescript((ROOT / 'data' / 'seed.sql').read_text(encoding='utf-8'))
        if not connection.execute('SELECT COUNT(*) FROM transactions').fetchone()[0]:
            seed = [('食堂午餐', 18, '餐饮'), ('公交地铁', 4, '交通'),
                    ('购买课程资料', 35, '学习'), ('文具店笔记本', 22, '学习'),
                    ('超市日用品', 46, '购物'), ('电影票', 38, '娱乐'),
                    ('手机话费', 50, '生活缴费'), ('咖啡店拿铁', 19, '餐饮')]
            for description, amount, category in seed:
                prediction = MODEL.predict(description)
                connection.execute(
                    'INSERT INTO transactions(description,amount,category,ai_category,confidence,'
                    'needs_review,created_at) VALUES(?,?,?,?,?,?,?)',
                    (description, amount, category, prediction['category'],
                     prediction['confidence'], 0, now()),
                )
    connection.close()


def validate_text(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 120:
        raise ValueError('描述须为1至120个字符')
    return value.strip()


def validate_money(value, allow_zero=False):
    if isinstance(value, bool) or value is None:
        raise ValueError('金额须为数字')
    try:
        number = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError('金额须为数字') from error
    minimum = Decimal('0') if allow_zero else Decimal('0.01')
    if not number.is_finite() or not minimum <= number <= Decimal('1000000'):
        raise ValueError(f'金额须在{minimum}至1000000元之间')
    if number != number.quantize(Decimal('0.01')):
        raise ValueError('金额最多保留两位小数')
    return float(number)


def validate_category(value):
    if value not in LABELS:
        raise ValueError('无效类别')
    return value


def dashboard(page=1, review_only=False):
    connection = connect()
    condition = ' WHERE needs_review=1' if review_only else ''
    record_count = connection.execute('SELECT COUNT(*) FROM transactions' + condition).fetchone()[0]
    page_count = max(1, (record_count + 29) // 30)
    page = min(page, page_count)
    rows = [dict(row) for row in connection.execute(
        'SELECT * FROM transactions' + condition + ' ORDER BY id DESC LIMIT 30 OFFSET ?',
        ((page - 1) * 30,))]
    budgets = {row['category']: {'limit': row['monthly_limit'], 'spent': 0}
               for row in connection.execute('SELECT * FROM budgets')}
    month = datetime.date.today().strftime('%Y-%m')
    for row in connection.execute(
        'SELECT category,SUM(amount) spent FROM transactions '
        'WHERE substr(created_at,1,7)=? GROUP BY category', (month,),
    ):
        budgets[row['category']]['spent'] = round(row['spent'], 2)
    for budget in budgets.values():
        budget['ratio'] = round(budget['spent'] / budget['limit'], 3) if budget['limit'] else 0
        budget['over_budget'] = budget['spent'] > budget['limit']
    goal = dict(connection.execute('SELECT * FROM goals WHERE id=1').fetchone())
    review_count = connection.execute(
        'SELECT COUNT(*) FROM transactions WHERE needs_review=1').fetchone()[0]
    connection.close()
    return {
        'transactions': rows, 'budgets': budgets, 'goal': goal,
        'page': page, 'page_count': page_count, 'record_count': record_count,
        'month': month, 'monthly_total': round(sum(item['spent'] for item in budgets.values()), 2),
        'review_count': review_count,
        'disclaimer': '模拟数据，仅用于预算与金融教育。AI分类可能出错，请核对并人工确认。',
    }


class Handler(BaseHTTPRequestHandler):
    def send_json(self, value, status=200):
        content = json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(content)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == '/api/dashboard':
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            try:
                page = int(query.get('page', ['1'])[0])
                if page < 1:
                    raise ValueError('页码须为正整数')
            except ValueError:
                return self.send_json({'error': '页码须为正整数'}, 400)
            return self.send_json(dashboard(page, query.get('review', ['0'])[0] == '1'))
        if path == '/api/health':
            return self.send_json({'status': 'ok', 'database': 'sqlite', 'model': 'local-naive-bayes'})
        if path == '/':
            path = '/static/index.html'
        if not path.startswith('/static/'):
            return self.send_json({'error': '资源不存在'}, 404)
        file = (STATIC / urllib.parse.unquote(path[len('/static/'):])).resolve()
        if STATIC not in file.parents or not file.is_file():
            return self.send_json({'error': '资源不存在'}, 404)
        content = file.read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', (mimetypes.guess_type(file)[0] or 'application/octet-stream')
                         + '; charset=utf-8')
        self.send_header('Content-Length', str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self):
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 <= length <= 10000:
                return self.send_json({'error': '请求过大'}, 413)
            payload = json.loads(self.rfile.read(length) or b'{}')
            if not isinstance(payload, dict):
                raise ValueError('请求须为JSON对象')
            self.process_post(urllib.parse.urlparse(self.path).path, payload)
        except (ValueError, UnicodeDecodeError) as error:
            self.send_json({'error': str(error)}, 400)
        except sqlite3.Error:
            self.send_json({'error': '数据库操作失败，请稍后重试'}, 500)

    def process_post(self, path, payload):
        if path == '/api/classify':
            return self.send_json(MODEL.predict(validate_text(payload.get('description'))))
        if path == '/api/transactions':
            description = validate_text(payload.get('description'))
            amount = validate_money(payload.get('amount'))
            prediction = MODEL.predict(description)
            category = validate_category(payload.get('category', prediction['category']))
            connection = connect()
            with connection:
                cursor = connection.execute(
                    'INSERT INTO transactions(description,amount,category,ai_category,confidence,'
                    'needs_review,created_at) VALUES(?,?,?,?,?,?,?)',
                    (description, amount, category, prediction['category'],
                     prediction['confidence'], 1, now()),
                )
                record_id = cursor.lastrowid
            connection.close()
            return self.send_json({'id': record_id, 'prediction': prediction,
                                   'category': category, 'needs_review': True}, 201)
        match = re.fullmatch(r'/api/transactions/(\d+)/category', path)
        if match:
            category = validate_category(payload.get('category'))
            connection = connect()
            with connection:
                cursor = connection.execute(
                    'UPDATE transactions SET category=?,needs_review=0 WHERE id=?',
                    (category, int(match[1])),
                )
            connection.close()
            if not cursor.rowcount:
                return self.send_json({'error': '记录不存在'}, 404)
            return self.send_json({'updated': True})
        if path == '/api/budgets':
            category = validate_category(payload.get('category'))
            limit = validate_money(payload.get('monthly_limit'), allow_zero=True)
            connection = connect()
            with connection:
                connection.execute('UPDATE budgets SET monthly_limit=? WHERE category=?', (limit, category))
            connection.close()
            return self.send_json({'updated': True})
        if path == '/api/goal':
            name = validate_text(payload.get('name'))
            target = validate_money(payload.get('target'))
            saved = validate_money(payload.get('saved'), allow_zero=True)
            due = payload.get('due_month', '')
            if not isinstance(due, str) or not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', due):
                raise ValueError('目标月份须为YYYY-MM')
            if saved > target:
                raise ValueError('已储蓄金额不能超过目标金额')
            connection = connect()
            with connection:
                connection.execute(
                    'UPDATE goals SET name=?,target=?,saved=?,due_month=? WHERE id=1',
                    (name, target, saved, due),
                )
            connection.close()
            return self.send_json({'updated': True})
        self.send_json({'error': '接口不存在'}, 404)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='青禾预算助手，本机课程原型')
    parser.add_argument('--host', default='127.0.0.1', help='监听地址，部署时可指定0.0.0.0')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--reset', action='store_true', help='清除模拟记录后重新初始化')
    parser.add_argument('--init-only', action='store_true', help='初始化后退出')
    args = parser.parse_args()
    init_db(args.reset)
    if not args.init_only:
        print(f'青禾预算助手 http://{args.host}:{args.port}', flush=True)
        try:
            ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()
        except KeyboardInterrupt:
            print('服务已停止')
