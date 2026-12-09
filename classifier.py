"""本地消费分类模型。语料全部为人工构造的模拟数据。"""

import argparse
import json
import math
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).parent
LABELS = ['餐饮', '交通', '学习', '购物', '娱乐', '生活缴费']
STOP_WORDS = {'消费', '支付', '订单', '交易', '微信', '支付宝', '使用', '购买'}


def tokens(text):
    """抽取中文二元片段及字母/数字词元，不需要外部分词库。"""
    words = re.findall(r'[\u4e00-\u9fff]+|[a-z0-9]+', text.lower())
    result = []
    for word in words:
        if word in STOP_WORDS:
            continue
        if len(word) > 2 and all('\u4e00' <= char <= '\u9fff' for char in word):
            result.extend(word[index:index + 2] for index in range(len(word) - 1))
        else:
            result.append(word)
    return result


def load_data():
    return json.loads((ROOT / 'data' / 'transactions.json').read_text(encoding='utf-8'))


def split_data(rows):
    """固定每类前两条为留出集，训练与评估互不混入。"""
    train, test = [], []
    counts = Counter()
    for row in rows:
        destination = test if counts[row['label']] < 2 else train
        destination.append(row)
        counts[row['label']] += 1
    return train, test


class NaiveBayes:
    def fit(self, rows):
        self.documents = Counter()
        self.words = {label: Counter() for label in LABELS}
        for row in rows:
            label = row['label']
            self.documents[label] += 1
            self.words[label].update(tokens(row['text']))
        self.vocabulary = set().union(*(counter.keys() for counter in self.words.values()))
        self.total_words = {label: sum(counter.values()) for label, counter in self.words.items()}
        return self

    def predict(self, text):
        features = tokens(text)
        # 未见词不属于已学习词表，忽略其似然，避免偏向训练词数较少的类别。
        known = [token for token in features if token in self.vocabulary]
        scores = {}
        size = max(1, len(self.vocabulary))
        document_count = sum(self.documents.values())
        for label in LABELS:
            score = math.log((self.documents[label] + 1) / (document_count + len(LABELS)))
            for token in known:
                score += math.log((self.words[label][token] + 1) / (self.total_words[label] + size))
            scores[label] = score
        maximum = max(scores.values())
        probabilities = {label: math.exp(value - maximum) for label, value in scores.items()}
        denominator = sum(probabilities.values())
        ranked = sorted(
            ((label, value / denominator) for label, value in probabilities.items()),
            key=lambda item: item[1], reverse=True,
        )
        return {
            'category': ranked[0][0], 'confidence': round(ranked[0][1], 4),
            'alternatives': [{'category': label, 'confidence': round(probability, 4)}
                             for label, probability in ranked[:3]],
            'keywords': list(dict.fromkeys(known))[:5], 'known_token_count': len(known),
            'needs_review': ranked[0][1] < 0.45 or not known,
        }


def evaluate():
    train, test = split_data(load_data())
    model = NaiveBayes().fit(train)
    matrix = {label: {predicted: 0 for predicted in LABELS} for label in LABELS}
    predictions = []
    for row in test:
        prediction = model.predict(row['text'])
        matrix[row['label']][prediction['category']] += 1
        predictions.append({**row, 'prediction': prediction['category'],
                            'confidence': prediction['confidence']})
    recalls, precisions, f1_scores = {}, {}, {}
    for label in LABELS:
        true_positive = matrix[label][label]
        actual = sum(matrix[label].values())
        predicted = sum(matrix[source][label] for source in LABELS)
        recall = true_positive / actual if actual else 0
        precision = true_positive / predicted if predicted else 0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0
        recalls[label] = round(recall, 4)
        precisions[label] = round(precision, 4)
        f1_scores[label] = round(f1, 4)
    return {
        'train_size': len(train), 'test_size': len(test),
        'accuracy': round(sum(matrix[label][label] for label in LABELS) / len(test), 4),
        'macro_f1': round(sum(f1_scores.values()) / len(LABELS), 4),
        'per_class_recall': recalls, 'per_class_precision': precisions,
        'per_class_f1': f1_scores, 'confusion_matrix': matrix, 'predictions': predictions,
        'method': 'Multinomial Naive Bayes, Laplace smoothing, fixed stratified holdout (2/class)',
        'data_provenance': '48 synthetic examples; no real-user data, external dataset or pretrained model',
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='运行固定留出集评估')
    parser.add_argument('--evaluate', action='store_true')
    parser.parse_args()
    print(json.dumps(evaluate(), ensure_ascii=False, indent=2))
