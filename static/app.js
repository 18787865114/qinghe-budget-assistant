const categories = ['餐饮', '交通', '学习', '购物', '娱乐', '生活缴费'];
const select = (selector) => document.querySelector(selector);
let currentData;
let predictionRequest = 0;
let predictionTimer;
let manualCategory = false;
let recordPage = 1;

async function request(url, data) {
  const options = data === undefined ? {} : {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  };
  const response = await fetch(url, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || '请求失败');
  return result;
}

function money(value) {
  return '¥' + Number(value).toFixed(2);
}

function escapeHtml(value) {
  const element = document.createElement('span');
  element.textContent = String(value);
  return element.innerHTML;
}

async function refresh() {
  const pendingOnly = select('#pending-only').checked ? '1' : '0';
  currentData = await request(`/api/dashboard?page=${recordPage}&review=${pendingOnly}`);
  const data = currentData;
  recordPage = data.page;
  select('#record-page').textContent = `第 ${data.page} / ${data.page_count} 页，共 ${data.record_count} 笔`;
  select('#previous-page').disabled = data.page <= 1;
  select('#next-page').disabled = data.page >= data.page_count;
  select('#disclaimer').textContent = data.disclaimer;
  select('#goal-name').textContent = data.goal.name;
  select('#goal-saved').textContent = money(data.goal.saved);
  select('#goal-target').textContent = money(data.goal.target);
  const ratio = Math.min(100, data.goal.saved / data.goal.target * 100);
  select('#goal-progress').style.width = ratio + '%';
  select('#goal-meta').textContent = `目标月份 ${data.goal.due_month} · 完成 ${ratio.toFixed(0)}%`;
  select('#review-count').textContent = data.review_count;
  select('#total').textContent = money(data.monthly_total);

  select('#budgets').innerHTML = Object.entries(data.budgets).map(([name, budget]) => {
    const width = budget.limit ? Math.min(100, budget.ratio * 100) : (budget.spent ? 100 : 0);
    const warning = budget.over_budget ? ' · 已超预算' : '';
    return `<div class="budget-item ${budget.over_budget ? 'warn' : ''}">
      <span class="b-name">${name}</span>
      <div class="b-track"><span style="width:${width}%"></span></div>
      <span class="b-num">${money(budget.spent)} / ${money(budget.limit)}${warning}</span>
    </div>`;
  }).join('');

  select('#records').innerHTML = data.transactions.map((record) => {
    const options = categories.map((category) =>
      `<option ${category === record.category ? 'selected' : ''}>${category}</option>`).join('');
    const status = record.needs_review ? '待复核' : '已确认';
    return `<tr>
      <td>${escapeHtml(record.description)}</td>
      <td><span class="tag">${record.category}</span></td>
      <td>${money(record.amount)}</td>
      <td>${record.ai_category} ${(record.confidence * 100).toFixed(1)}%<br>
        <span class="pending">${status}</span></td>
      <td>${record.created_at}</td>
      <td><select class="review-select" data-record="${record.id}" aria-label="复核类别">${options}</select>
        <button class="review-button" data-review="${record.id}">确认分类</button></td>
    </tr>`;
  }).join('');
  select('#budget-limit').value = data.budgets[select('#budget-category').value].limit;
  select('#goal-edit-name').value = data.goal.name;
  select('#goal-edit-target').value = data.goal.target;
  select('#goal-edit-saved').value = data.goal.saved;
  select('#goal-edit-month').value = data.goal.due_month;
}

select('#description').addEventListener('input', () => {
  clearTimeout(predictionTimer);
  const requestId = ++predictionRequest;
  manualCategory = false;
  select('#category').value = '';
  const description = select('#description').value.trim();
  if (!description) {
    select('#ai-result').textContent = '输入描述后生成建议，提交前可人工选择类别。';
    return;
  }
  predictionTimer = setTimeout(async () => {
    try {
      const result = await request('/api/classify', { description });
      if (requestId !== predictionRequest) return;
      if (!manualCategory) select('#category').value = result.category;
      const keywords = result.keywords.join('、') || '训练词表未覆盖';
      const warning = result.needs_review ? ' · 请人工确认' : '';
      select('#ai-result').textContent = `建议 ${result.category} · 置信度 ${(result.confidence * 100).toFixed(1)}% · 依据词 ${keywords}${warning}`;
    } catch (error) {
      if (requestId !== predictionRequest) return;
      select('#ai-result').textContent = error.message;
    }
  }, 250);
});

select('#category').addEventListener('change', () => {
  manualCategory = true;
});

select('#pending-only').addEventListener('change', async () => {
  recordPage = 1;
  try {
    await refresh();
  } catch (error) {
    select('#records-message').textContent = error.message;
  }
});

for (const [selector, direction] of [['#previous-page', -1], ['#next-page', 1]]) {
  select(selector).addEventListener('click', async () => {
    recordPage += direction;
    try {
      await refresh();
    } catch (error) {
      recordPage -= direction;
      select('#records-message').textContent = error.message;
    }
  });
}

select('#entry-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const button = select('#entry-form button[type="submit"]');
  button.disabled = true;
  ++predictionRequest;
  clearTimeout(predictionTimer);
  try {
    await request('/api/transactions', {
      description: select('#description').value,
      amount: select('#amount').value,
      category: select('#category').value,
    });
    select('#form-message').textContent = '已保存，请在最近记录中人工复核分类。';
    recordPage = 1;
    event.target.reset();
    select('#ai-result').textContent = '输入描述后生成建议，提交前可人工选择类别。';
    await refresh();
  } catch (error) {
    select('#form-message').textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

select('#records').addEventListener('click', async (event) => {
  const button = event.target.closest('[data-review]');
  if (!button) return;
  const id = button.dataset.review;
  button.disabled = true;
  try {
    await request(`/api/transactions/${id}/category`, {
      category: select(`[data-record="${id}"]`).value,
    });
    await refresh();
    select('#records-message').textContent = '人工复核已保存，预算统计已同步更新。';
  } catch (error) {
    select('#records-message').textContent = error.message;
    button.disabled = false;
  }
});

select('#budget-category').addEventListener('change', () => {
  select('#budget-limit').value = currentData.budgets[select('#budget-category').value].limit;
});

select('#budget-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  try {
    await request('/api/budgets', {
      category: select('#budget-category').value,
      monthly_limit: select('#budget-limit').value,
    });
    await refresh();
    select('#budget-message').textContent = '预算额度已更新。';
  } catch (error) {
    select('#budget-message').textContent = error.message;
  }
});

select('#goal-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  try {
    await request('/api/goal', {
      name: select('#goal-edit-name').value,
      target: select('#goal-edit-target').value,
      saved: select('#goal-edit-saved').value,
      due_month: select('#goal-edit-month').value,
    });
    await refresh();
    select('#goal-message').textContent = '模拟目标已更新。';
  } catch (error) {
    select('#goal-message').textContent = error.message;
  }
});

refresh().catch(() => {
  select('#disclaimer').textContent = '服务未连接，请先按README启动服务。';
});
