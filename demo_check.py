"""在临时数据库中排练HTTP演示闭环。"""

import argparse
import contextlib
import datetime
import json
import platform
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

import server


@contextlib.contextmanager
def running_server():
    http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{http.server_port}'
    finally:
        http.shutdown()
        http.server_close()
        thread.join()


def call(base, path, payload=None):
    body = None if payload is None else json.dumps(payload).encode('utf-8')
    request = urllib.request.Request(base + path, data=body,
                                     headers={'Content-Type': 'application/json'})
    try:
        response = urllib.request.urlopen(request, timeout=10)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        return response.status, json.load(response)


def rehearse():
    checks = []

    def verify(name, condition, actual):
        checks.append({'check': name, 'passed': bool(condition), 'actual': actual})
        if not condition:
            raise RuntimeError(f'{name} failed: {actual}')

    original_database = server.DB
    try:
        with tempfile.TemporaryDirectory(prefix='qinghe-rehearsal-') as temporary:
            server.DB = Path(temporary) / 'demo.db'
            server.init_db()
            with running_server() as base:
                status, data = call(base, '/api/dashboard')
                verify('初始化8笔模拟流水，总额232元', status == 200 and
                       data['record_count'] == 8 and data['monthly_total'] == 232, data['monthly_total'])
                _, prediction = call(base, '/api/classify', {'description': '咖啡店美式咖啡'})
                verify('AI返回类别置信度和依据词', prediction['category'] == '餐饮' and
                       bool(prediction['keywords']), prediction)
                status, record = call(base, '/api/transactions', {
                    'description': '咖啡店美式咖啡', 'amount': 22, 'category': '餐饮'})
                verify('保存后待复核', status == 201 and record['needs_review'], record)
                _, data = call(base, '/api/dashboard')
                verify('新增后总额254元', data['monthly_total'] == 254 and
                       data['review_count'] == 1, data['monthly_total'])
                status, _ = call(base, f"/api/transactions/{record['id']}/category", {'category': '学习'})
                _, data = call(base, '/api/dashboard')
                latest = data['transactions'][0]
                verify('人工复核保留AI建议并清除待复核', status == 200 and
                       latest['category'] == '学习' and latest['ai_category'] == '餐饮' and
                       data['review_count'] == 0, latest)
                status, result = call(base, '/api/transactions', {
                    'description': '异常金额演练', 'amount': 0, 'category': '餐饮'})
                verify('零金额返回400', status == 400, result)
                _, prediction = call(base, '/api/classify', {'description': 'zzqvvxx'})
                verify('未知词提示人工确认', prediction['needs_review'] and
                       prediction['known_token_count'] == 0, prediction)
                status, _ = call(base, '/api/budgets', {'category': '学习', 'monthly_limit': 200})
                verify('预算更新成功', status == 200, status)
                status, _ = call(base, '/api/goal', {
                    'name': '图书储蓄', 'target': 500, 'saved': 100, 'due_month': '2027-07'})
                verify('目标更新成功', status == 200, status)
            with running_server() as base:
                _, data = call(base, '/api/dashboard')
                verify('服务重启后流水预算目标仍可查询', data['monthly_total'] == 254 and
                       data['budgets']['学习']['limit'] == 200 and data['goal']['saved'] == 100,
                       {'total': data['monthly_total'], 'budget': data['budgets']['学习']['limit'],
                        'saved': data['goal']['saved']})
            server.init_db(reset=True)
            data = server.dashboard()
            verify('重置恢复初始8笔232元', data['record_count'] == 8 and
                   data['monthly_total'] == 232, data['monthly_total'])
    finally:
        server.DB = original_database
    return {
        'run_at': datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(),
        'environment': f'{platform.system()} {platform.release()}, Python {platform.python_version()}',
        'method': 'HTTP/API rehearsal with an isolated temporary SQLite database',
        'checks': checks, 'passed': all(item['passed'] for item in checks),
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='自动排练课程演示流程')
    parser.add_argument('--output', type=Path, help='可选的JSON证据输出路径')
    args = parser.parse_args()
    result = rehearse()
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + '\n', encoding='utf-8')
    print(text)
