const 投递台 = {
  async getJSON(url, opt) {
    const r = await fetch(url, opt);
    if (r.status === 401) { location.href = '/login'; throw new Error('未登录'); }
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.错误 || data.error || r.statusText);
    return data;
  },
  async postJSON(url, body) {
    return this.getJSON(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {}),
    });
  },
  安全文本(s) {
    const d = document.createElement('div');
    d.textContent = s == null ? '' : String(s);
    return d.innerHTML;
  },
  徽章(状态) {
    const span = document.createElement('span');
    span.className = '徽章 ' + (状态 || '');
    span.textContent = 状态 || '—';
    return span;
  },
  行(html) {
    const tr = document.createElement('tr');
    tr.innerHTML = html;
    return tr;
  },
  空态(msg) { return msg || '暂无数据'; },
  件边(件, 边) {
    // 件数与边数写在同一行旁：同生同灭以一个徽章表达，绝不拆到两处
    const d = document.createElement('div');
    d.className = '件边';
    const ok = Number(件) === Number(边);
    d.innerHTML = '<span class="件">件 '+投递台.安全文本(件)+'</span>'
      + '<span class="刀">/</span>'
      + '<span class="边">边 '+投递台.安全文本(边)+'</span>'
      + '<span class="徽章 '+(ok?'已投递':'死信')+'">'+(ok?'同生同灭':'半边')+'</span>';
    return d;
  },
};
