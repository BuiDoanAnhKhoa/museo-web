// Museo Web — Giao diện Web chính thức cho khách tham quan Bảo tàng Đà Nẵng.
const API_BASE = window.MUSEO_API_BASE ?? '';

const appEl = document.getElementById('app');
const toastEl = document.getElementById('toast');

const ICONS = {
  spark: `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 3l1.9 4.7L19 9.5l-4.2 3.3 1.4 5.2L12 15.1 7.8 18l1.4-5.2L5 9.5l5.1-1.8L12 3Z"/></svg>`,
  qr: `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><path d="M14 14h3v3h-3zm4 4h3v3h-3zm0-4h3m-7 4h3"/></svg>`,
  search: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>`,
  arrowRight: `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 12h14m-6-6 6 6-6 6"/></svg>`,
  arrowLeft: `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M19 12H5m6-6-6 6 6 6"/></svg>`,
  share: `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 12v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8M16 6l-4-4-4 4M12 2v13"/></svg>`,
  send: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/></svg>`,
  chevronDown: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg>`,
  zoom: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5M11 8v6M8 11h6"/></svg>`,
};

const state = {
  groups: [],
  topics: [],
  covers: new Map(),
  selectedGroup: 'ALL',
  searchQuery: '',
  loadedCatalog: false,
  chatTopicId: '',
  chatLoading: false,
  messages: [
    {
      role: 'bot',
      text: 'Xin chào! Bạn muốn tìm hiểu thêm về hiện vật, sự kiện hay khu trưng bày nào tại Bảo tàng Đà Nẵng?',
      sources: [],
    },
  ],
  lightboxItems: [],
  lightboxIndex: 0,
};

function apiUrl(path) {
  return `${API_BASE}${path}`;
}

function qrImageUrl(text) {
  return `https://api.qrserver.com/v1/create-qr-code/?size=220x220&margin=8&data=${encodeURIComponent(text)}`;
}

async function fetchJson(path, options = {}) {
  const res = await fetch(apiUrl(path), options);
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    throw new Error('Không thể đọc dữ liệu phản hồi từ máy chủ.');
  }
  if (!res.ok) {
    const detail = data && typeof data.detail === 'string' ? data.detail : `Không thể xử lý yêu cầu (HTTP ${res.status}).`;
    const err = new Error(detail);
    err.status = res.status;
    throw err;
  }
  return data;
}

function escapeHtml(str = '') {
  return String(str)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function formatBotText(str = '') {
  // Strip internal RAG chunk IDs (e.g. [DOC001_v1_001], [CUR_TOPIC005_01_v1_002]) for a natural visitor experience
  const cleaned = String(str)
    .replace(/\s*\[(?:DOC|CUR_TOPIC)[A-Z0-9_,\s-]*\]/g, '')
    .replace(/\s+([.,;:!?])/g, '$1')
    .replace(/[ \t]{2,}/g, ' ')
    .trim();
  return escapeHtml(cleaned).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
}

function showToast(message) {
  toastEl.textContent = message;
  toastEl.classList.remove('hidden');
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => toastEl.classList.add('hidden'), 2800);
}

async function ensureCatalog() {
  if (state.loadedCatalog) return;
  const [groups, topicsPage] = await Promise.all([
    fetchJson('/api/v1/groups'),
    fetchJson('/api/v1/topics?limit=100&offset=0'),
  ]);
  state.groups = groups;
  state.topics = topicsPage.items || [];
  state.loadedCatalog = true;
}

async function fetchCoverUrl(topicId) {
  if (state.covers.has(topicId)) return state.covers.get(topicId);
  try {
    const page = await fetchJson(`/api/v1/topics/${encodeURIComponent(topicId)}/assets?limit=1&offset=0`);
    const first = page.items?.[0];
    const url = first ? apiUrl(first.file_url) : null;
    state.covers.set(topicId, url);
    return url;
  } catch {
    state.covers.set(topicId, null);
    return null;
  }
}

let revealObserver = null;
function observeReveals() {
  if (revealObserver) revealObserver.disconnect();
  const els = document.querySelectorAll('.reveal');
  if (!els.length) return;
  if (!('IntersectionObserver' in window)) {
    els.forEach((el) => el.classList.add('is-visible'));
    return;
  }
  revealObserver = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        entry.target.classList.add('is-visible');
        revealObserver.unobserve(entry.target);
      }
    },
    { rootMargin: '40px 0px', threshold: 0.05 }
  );
  els.forEach((el) => revealObserver.observe(el));
}

function estimateReadMinutes(text = '') {
  const words = String(text).trim().split(/\s+/).filter(Boolean).length;
  return Math.max(1, Math.round(words / 220));
}

function makePreview(text = '', maxLen = 175) {
  const clean = String(text).replace(/\s+/g, ' ').trim();
  if (clean.length <= maxLen) return clean;
  return `${clean.slice(0, maxLen).replace(/\s+\S*$/, '')}…`;
}

function formatStoryParagraphs(text = '') {
  return String(text)
    .split(/\n{2,}/)
    .map((p) => p.trim())
    .filter(Boolean)
    .map((p) => `<p>${escapeHtml(p).replace(/\n/g, '<br/>')}</p>`)
    .join('');
}

function updateScrollProgress() {
  const bar = document.getElementById('scroll-progress');
  if (!bar) return;
  const doc = document.documentElement;
  const maxScroll = doc.scrollHeight - doc.clientHeight;
  const ratio = maxScroll > 40 ? Math.min(1, Math.max(0, window.scrollY / maxScroll)) : 0;
  bar.style.transform = `scaleX(${ratio})`;
}

window.addEventListener('scroll', updateScrollProgress, { passive: true });

let coverObserver = null;
function observeCoverImages() {
  if (coverObserver) coverObserver.disconnect();
  const containers = document.querySelectorAll('[data-cover-topic]');
  coverObserver = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        const el = entry.target;
        coverObserver.unobserve(el);
        const topicId = el.dataset.coverTopic;
        fetchCoverUrl(topicId).then((url) => {
          if (!document.body.contains(el)) return;
          el.classList.remove('loading');
          if (!url) return;
          const img = document.createElement('img');
          img.src = url;
          img.alt = topicId;
          img.loading = 'lazy';
          el.insertBefore(img, el.firstChild);
        });
      }
    },
    { rootMargin: '220px' }
  );
  containers.forEach((el) => coverObserver.observe(el));
}

function setActiveNav(key) {
  document.querySelectorAll('[data-nav]').forEach((el) => {
    el.classList.toggle('active', el.dataset.nav === key);
  });
}

// ---------- Lightbox ----------
const lightboxEl = document.getElementById('lightbox');
const lightboxImg = document.getElementById('lightbox-img');
const lightboxCaption = document.getElementById('lightbox-caption');

function openLightbox(items, index = 0) {
  state.lightboxItems = items;
  state.lightboxIndex = index;
  renderLightbox();
  lightboxEl.classList.remove('hidden');
}

function renderLightbox() {
  const item = state.lightboxItems[state.lightboxIndex];
  if (!item) return;
  lightboxImg.src = item.url;
  lightboxImg.alt = item.caption || '';
  lightboxCaption.textContent = `${item.caption || ''} · ${state.lightboxIndex + 1} / ${state.lightboxItems.length}`;
  const multi = state.lightboxItems.length > 1;
  document.getElementById('lightbox-prev').classList.toggle('hidden', !multi);
  document.getElementById('lightbox-next').classList.toggle('hidden', !multi);
}

function closeLightbox() {
  lightboxEl.classList.add('hidden');
  lightboxImg.src = '';
}

document.getElementById('lightbox-close').addEventListener('click', closeLightbox);
document.getElementById('lightbox-close-bg').addEventListener('click', closeLightbox);
document.getElementById('lightbox-prev').addEventListener('click', () => {
  state.lightboxIndex = (state.lightboxIndex - 1 + state.lightboxItems.length) % state.lightboxItems.length;
  renderLightbox();
});
document.getElementById('lightbox-next').addEventListener('click', () => {
  state.lightboxIndex = (state.lightboxIndex + 1) % state.lightboxItems.length;
  renderLightbox();
});
window.addEventListener('keydown', (e) => {
  if (lightboxEl.classList.contains('hidden')) return;
  if (e.key === 'Escape') closeLightbox();
  if (e.key === 'ArrowLeft') document.getElementById('lightbox-prev').click();
  if (e.key === 'ArrowRight') document.getElementById('lightbox-next').click();
});

// ---------- Optional App Modal ----------
const installModal = document.getElementById('install-modal');
document.getElementById('open-install-modal').addEventListener('click', () => {
  const route = parseRoute();
  const deepBtn = document.getElementById('deep-link-btn');
  deepBtn.href = route.page === 'topic' ? `museum://topic/${route.id}` : 'museum://topic/TOPIC005';
  installModal.classList.remove('hidden');
});
document.getElementById('install-close').addEventListener('click', () => installModal.classList.add('hidden'));
document.getElementById('install-close-bg').addEventListener('click', () => installModal.classList.add('hidden'));
document.getElementById('dismiss-banner').addEventListener('click', () => {
  document.getElementById('app-banner').classList.add('hidden');
});
document.getElementById('copy-page-link').addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(window.location.href);
    showToast('Đã sao chép liên kết!');
  } catch {
    showToast(window.location.href);
  }
});

// ---------- Views ----------
async function renderHome() {
  setActiveNav('home');
  appEl.innerHTML = `<div class="state-box">Đang tải danh mục trưng bày...</div>`;
  try {
    await ensureCatalog();
  } catch (err) {
    appEl.innerHTML = `
      <div class="state-box">
        <p><strong>Không kết nối được với máy chủ</strong></p>
        <p class="small">${escapeHtml(err.message)}</p>
        <button class="btn btn--copper btn--sm" id="retry-home" type="button">Thử lại</button>
      </div>`;
    document.getElementById('retry-home').addEventListener('click', renderHome);
    return;
  }

  const featuredIds = ['TOPIC005', 'TOPIC013', 'TOPIC014'];
  const featured = featuredIds
    .map((id) => state.topics.find((t) => t.id === id))
    .filter(Boolean);

  appEl.innerHTML = `
    <section class="hero">
      <div class="hero__content">
        <span class="eyebrow">BẢO TÀNG ĐÀ NẴNG</span>
        <h1 class="hero__title">Khám phá <em>di sản Đà Nẵng</em> theo cách của riêng bạn</h1>
        <p class="hero__desc">
          Tra cứu 38 chủ đề trưng bày, chiêm ngưỡng tư liệu ảnh gốc và trò chuyện cùng trợ lý thuyết minh ngay trong hành trình tham quan.
        </p>
        <div class="hero__actions">
          <a href="#/chat" class="btn btn--copper">${ICONS.spark}<span>Hỏi trợ lý thuyết minh</span></a>
          <a href="#/qr" class="btn btn--outline">${ICONS.qr}<span>Mở bằng mã QR</span></a>
        </div>
        <div class="hero__stats">
          <div class="stat-tile"><strong>${state.groups.length}</strong><span>Nhóm trưng bày</span></div>
          <div class="stat-tile"><strong>${state.topics.length}</strong><span>Chủ đề lịch sử</span></div>
          <div class="stat-tile"><strong>236</strong><span>Ảnh tư liệu</span></div>
        </div>
      </div>

      <div class="hero__visual">
        ${
          featured[0]
            ? `<a class="hero__frame" href="#/topics/${featured[0].id}" data-hero-topic="${featured[0].id}">
                <div class="hero__frame-caption">${escapeHtml(featured[0].title)}</div>
              </a>`
            : ''
        }
        <div class="hero__stack">
          ${featured
            .slice(1, 3)
            .map(
              (t) => `<a class="hero__frame" href="#/topics/${t.id}" data-hero-topic="${t.id}">
                <div class="hero__frame-caption">${escapeHtml(t.title)}</div>
              </a>`
            )
            .join('')}
        </div>
      </div>
    </section>

    <section class="controls-panel">
      <div class="search-bar">
        ${ICONS.search}
        <input id="topic-search" type="search" placeholder="Tìm chủ đề, sự kiện lịch sử (ví dụ: Sa Huỳnh, Điện Hải, Mẹ Nhu...)" value="${escapeHtml(state.searchQuery)}" />
      </div>

      <div class="chips" id="group-chips">
        <button class="chip ${state.selectedGroup === 'ALL' ? 'active' : ''}" data-group="ALL">Tất cả (${state.topics.length})</button>
        ${state.groups
          .map((g, idx) => {
            const cnt = state.topics.filter((t) => t.group_id === g.id).length;
            return `<button class="chip ${state.selectedGroup === g.id ? 'active' : ''}" data-group="${escapeHtml(g.id)}">0${idx + 1} · ${escapeHtml(g.title)} (${cnt})</button>`;
          })
          .join('')}
      </div>
    </section>

    <div class="section-header">
      <h2>Không gian trưng bày</h2>
      <span id="topic-count" class="muted small"></span>
    </div>

    <div id="topic-grid" class="topic-grid"></div>
  `;

  document.querySelectorAll('[data-hero-topic]').forEach((frame) => {
    const id = frame.dataset.heroTopic;
    fetchCoverUrl(id).then((url) => {
      if (!url || !document.body.contains(frame)) return;
      const img = document.createElement('img');
      img.src = url;
      img.alt = id;
      frame.insertBefore(img, frame.firstChild);
    });
  });

  document.getElementById('topic-search').addEventListener('input', (e) => {
    state.searchQuery = e.target.value;
    renderTopicGrid();
  });

  document.getElementById('group-chips').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-group]');
    if (!btn) return;
    state.selectedGroup = btn.dataset.group;
    document.querySelectorAll('#group-chips .chip').forEach((c) => {
      c.classList.toggle('active', c.dataset.group === state.selectedGroup);
    });
    renderTopicGrid();
  });

  renderTopicGrid();
}

function renderTopicGrid() {
  const grid = document.getElementById('topic-grid');
  const countEl = document.getElementById('topic-count');
  const q = state.searchQuery.trim().toLowerCase();
  const groupById = new Map(state.groups.map((g) => [g.id, g.title]));

  const filtered = state.topics.filter((t) => {
    if (state.selectedGroup !== 'ALL' && t.group_id !== state.selectedGroup) return false;
    if (!q) return true;
    return (
      t.title.toLowerCase().includes(q) ||
      t.id.toLowerCase().includes(q) ||
      (t.summary || '').toLowerCase().includes(q)
    );
  });

  countEl.textContent = `${filtered.length} / ${state.topics.length} chủ đề`;

  if (!filtered.length) {
    grid.innerHTML = `<div class="state-box" style="grid-column:1/-1">Không tìm thấy chủ đề phù hợp với "<strong>${escapeHtml(state.searchQuery)}</strong>".</div>`;
    return;
  }

  grid.innerHTML = filtered
    .map(
      (t, i) => `
      <a class="topic-card reveal" style="--reveal-delay:${Math.min((i % 9) * 40, 280)}ms" href="#/topics/${encodeURIComponent(t.id)}">
        <div class="topic-card__media loading" data-cover-topic="${escapeHtml(t.id)}">
          <span class="topic-card__tag">${escapeHtml(t.id)}</span>
        </div>
        <div class="topic-card__body">
          <div class="topic-card__group">${escapeHtml(groupById.get(t.group_id) || '')}</div>
          <h3 class="topic-card__title">${escapeHtml(t.title)}</h3>
          <p class="topic-card__summary">${escapeHtml(t.summary || 'Đang cập nhật phần giới thiệu.')}</p>
          <div class="topic-card__footer">
            <span>Xem chi tiết</span>
            ${ICONS.arrowRight}
          </div>
        </div>
      </a>`
    )
    .join('');

  observeCoverImages();
  observeReveals();
}

async function renderTopicDetail(topicId) {
  setActiveNav('home');
  window.scrollTo({ top: 0, behavior: 'instant' });
  appEl.innerHTML = `<div class="state-box">Đang tải nội dung chủ đề...</div>`;

  try {
    await ensureCatalog().catch(() => {});
    const [topic, assetsPage, storiesRes] = await Promise.all([
      fetchJson(`/api/v1/topics/${encodeURIComponent(topicId)}`),
      fetchJson(`/api/v1/topics/${encodeURIComponent(topicId)}/assets?limit=100&offset=0`),
      fetchJson(`/api/v1/topics/${encodeURIComponent(topicId)}/stories`).catch(() => ({ items: [] })),
    ]);
    const assets = assetsPage.items || [];
    const stories = storiesRes.items || [];
    const group = state.groups.find((g) => g.id === topic.group_id);
    const idx = state.topics.findIndex((t) => t.id === topic.id);
    const prevTopic = idx > 0 ? state.topics[idx - 1] : null;
    const nextTopic = idx >= 0 && idx < state.topics.length - 1 ? state.topics[idx + 1] : null;

    const lightboxItems = assets.map((a, i) => ({
      url: apiUrl(a.file_url),
      caption: `${topic.title} — Ảnh ${i + 1}`,
    }));

    const shareUrl = `${window.location.origin}/topics/${encodeURIComponent(topic.id)}`;

    const storiesHtml = stories.length
      ? `<section class="stories-wrap reveal">
          <div class="stories-header">
            <div>
              <div class="eyebrow">CÂU CHUYỆN & TƯ LIỆU</div>
              <h3>Khám phá chuyên sâu (${stories.length})</h3>
            </div>
            ${
              stories.length > 1
                ? `<button id="toggle-all-stories" class="btn btn--outline btn--xs" type="button">Mở tất cả</button>`
                : ''
            }
          </div>
          <div class="stories-stack">
            ${stories
              .map((s, sIdx) => {
                const num = String(sIdx + 1).padStart(2, '0');
                const mins = estimateReadMinutes(s.text);
                const teaser = makePreview(s.text, 165);
                return `
              <article class="story-accordion reveal" style="--reveal-delay:${Math.min(sIdx * 55, 220)}ms" data-story-card>
                <button class="story-accordion__trigger" type="button" aria-expanded="false">
                  <span class="story-accordion__num">${num}</span>
                  <div class="story-accordion__head">
                    <h4 class="story-accordion__title">${escapeHtml(s.title)}</h4>
                    <p class="story-accordion__teaser">${escapeHtml(teaser)}</p>
                    <div class="story-accordion__meta">
                      <span>~${mins} phút đọc</span>
                      <span>·</span>
                      <span data-story-hint>Bấm để đọc chi tiết</span>
                    </div>
                  </div>
                  <span class="story-accordion__chevron" aria-hidden="true">${ICONS.chevronDown}</span>
                </button>
                <div class="story-accordion__panel">
                  <div class="story-accordion__inner">
                    <div class="story-accordion__body">
                      ${formatStoryParagraphs(s.text)}
                      <div class="story-accordion__footer">
                        <button class="story-collapse-btn" type="button">Thu gọn ▴</button>
                      </div>
                    </div>
                  </div>
                </div>
              </article>`;
              })
              .join('')}
          </div>
        </section>`
      : '';

    appEl.innerHTML = `
      <div class="back-row">
        <a href="#/" class="btn btn--outline btn--sm">${ICONS.arrowLeft}<span>Tất cả trưng bày</span></a>
        <button id="share-topic-btn" class="btn btn--outline btn--sm" type="button">${ICONS.share}<span>Chia sẻ liên kết</span></button>
      </div>

      ${
        assets.length
          ? `<div class="detail-banner" id="hero-img">
              <img src="${apiUrl(assets[0].file_url)}" alt="${escapeHtml(topic.title)}" />
              <span class="detail-banner__zoom">${ICONS.zoom}<span>Phóng to ảnh</span></span>
              <div class="detail-banner__overlay">
                <div class="eyebrow">${group ? escapeHtml(group.title) : escapeHtml(topic.id)}</div>
                <h1 class="detail-title">${escapeHtml(topic.title)}</h1>
              </div>
            </div>`
          : `<div style="margin-bottom:20px">
              <div class="eyebrow">${group ? escapeHtml(group.title) : escapeHtml(topic.id)}</div>
              <h1 class="detail-title">${escapeHtml(topic.title)}</h1>
            </div>`
      }

      <div class="detail-layout">
        <div>
          <section class="detail-overview reveal">
            <div class="eyebrow">TỔNG QUAN CHỦ ĐỀ</div>
            <p class="detail-overview__lead">${escapeHtml(topic.summary || 'Đang cập nhật phần giới thiệu tổng quan cho khu trưng bày này.')}</p>
            <div class="detail-meta-row">
              ${group ? `<span class="meta-pill">Nhóm: <strong>${escapeHtml(group.title)}</strong></span>` : ''}
              <span class="meta-pill"><strong>${assets.length}</strong> hình ảnh trưng bày</span>
              ${stories.length ? `<span class="meta-pill"><strong>${stories.length}</strong> bài thuyết minh</span>` : ''}
            </div>
          </section>

          <section class="detail-section reveal">
            <h3>Thư viện hình ảnh (${assets.length})</h3>
            <p class="muted small" style="margin-bottom:10px">Chạm vào ảnh để phóng to toàn màn hình.</p>
            ${
              assets.length
                ? `<div class="gallery-grid">
                    ${assets
                      .map(
                        (a, i) => `
                      <button class="gallery-tile reveal" style="--reveal-delay:${Math.min((i % 8) * 35, 245)}ms" type="button" data-img-idx="${i}">
                        <img src="${apiUrl(a.file_url)}" alt="${escapeHtml(topic.title)} - Ảnh ${i + 1}" loading="lazy" />
                      </button>`
                      )
                      .join('')}
                  </div>`
                : `<p class="muted">Chủ đề này hiện chưa có hình ảnh.</p>`
            }
          </section>

          ${storiesHtml}

          <div class="topic-pager">
            ${
              prevTopic
                ? `<a class="pager-card" href="#/topics/${prevTopic.id}">
                    <span class="eyebrow">← Chủ đề trước</span>
                    <strong>${escapeHtml(prevTopic.title)}</strong>
                  </a>`
                : `<div></div>`
            }
            ${
              nextTopic
                ? `<a class="pager-card pager-card--next" href="#/topics/${nextTopic.id}">
                    <span class="eyebrow">Chủ đề tiếp theo →</span>
                    <strong>${escapeHtml(nextTopic.title)}</strong>
                  </a>`
                : `<div></div>`
            }
          </div>
        </div>

        <aside class="detail-aside">
          <div>
            <div class="eyebrow">TRỢ LÝ THUYẾT MINH</div>
            <h4>Tìm hiểu thêm về chủ đề này</h4>
          </div>
          <p class="muted small" style="margin:0">
            Cần tóm tắt nhanh hay hỏi sâu về một hiện vật cụ thể? Hỏi ngay trợ lý AI của bảo tàng.
          </p>
          <button id="ask-topic-btn" class="btn btn--copper" type="button">${ICONS.spark}<span>Đặt câu hỏi ngay</span></button>
          <a href="museum://topic/${encodeURIComponent(topic.id)}" class="btn btn--outline btn--sm">Mở trên ứng dụng</a>

          <div style="border-top:1px solid var(--border);padding-top:14px;text-align:center">
            <div class="eyebrow" style="margin-bottom:8px">MÃ QR CHIA SẺ</div>
            <div class="qr-preview-box">
              <img src="${qrImageUrl(shareUrl)}" alt="QR ${escapeHtml(topic.id)}" />
            </div>
            <p class="muted small" style="margin:8px 0 0;word-break:break-all">${escapeHtml(shareUrl)}</p>
          </div>
        </aside>
      </div>
    `;

    // Wire story accordion cards
    const storyCards = Array.from(document.querySelectorAll('[data-story-card]'));
    const toggleAllBtn = document.getElementById('toggle-all-stories');

    function setCardOpen(card, open) {
      card.classList.toggle('is-open', open);
      const trigger = card.querySelector('.story-accordion__trigger');
      const hint = card.querySelector('[data-story-hint]');
      if (trigger) trigger.setAttribute('aria-expanded', String(open));
      if (hint) hint.textContent = open ? 'Đang mở · Bấm để thu gọn' : 'Bấm để đọc chi tiết';
    }

    function syncToggleAllLabel() {
      if (!toggleAllBtn) return;
      const allOpen = storyCards.length > 0 && storyCards.every((c) => c.classList.contains('is-open'));
      toggleAllBtn.textContent = allOpen ? 'Thu gọn tất cả' : 'Mở tất cả';
    }

    storyCards.forEach((card) => {
      card.querySelector('.story-accordion__trigger')?.addEventListener('click', () => {
        setCardOpen(card, !card.classList.contains('is-open'));
        syncToggleAllLabel();
      });
      card.querySelector('.story-collapse-btn')?.addEventListener('click', () => {
        setCardOpen(card, false);
        syncToggleAllLabel();
        card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      });
    });

    toggleAllBtn?.addEventListener('click', () => {
      const shouldOpen = !storyCards.every((c) => c.classList.contains('is-open'));
      storyCards.forEach((c) => setCardOpen(c, shouldOpen));
      syncToggleAllLabel();
    });

    observeReveals();
    updateScrollProgress();

    document.getElementById('hero-img')?.addEventListener('click', () => openLightbox(lightboxItems, 0));
    document.querySelectorAll('[data-img-idx]').forEach((btn) => {
      btn.addEventListener('click', () => openLightbox(lightboxItems, Number(btn.dataset.imgIdx)));
    });
    document.getElementById('ask-topic-btn').addEventListener('click', () => {
      state.chatTopicId = topic.id;
      window.location.hash = '#/chat';
    });
    document.getElementById('share-topic-btn').addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(shareUrl);
        showToast('Đã sao chép liên kết chủ đề!');
      } catch {
        showToast(shareUrl);
      }
    });
  } catch (err) {
    appEl.innerHTML = `
      <div class="state-box">
        <p>Không tìm thấy chủ đề <strong>${escapeHtml(topicId)}</strong>.</p>
        <p class="small">${escapeHtml(err.message)}</p>
        <a href="#/" class="btn btn--copper btn--sm">Quay lại trang chủ</a>
      </div>`;
  }
}

async function renderChat() {
  setActiveNav('chat');
  await ensureCatalog().catch(() => {});

  const suggestions = [
    'Người cổ ở Bàu Dũ sinh sống bằng phương thức nào?',
    'Súng thần công Thành Điện Hải được phát hiện ở đâu?',
    'Trận đánh của Mẹ Nhu và bảy dũng sĩ Thanh Khê diễn ra ngày nào?',
    'Phan Châu Trinh và phong trào Duy Tân có những ấn phẩm nào?',
  ];

  appEl.innerHTML = `
    <div class="chat-shell">
      <div class="chat-header">
        <div>
          <div class="eyebrow">TRỢ LÝ THUYẾT MINH</div>
          <h2>Hỏi đáp Bảo tàng Đà Nẵng</h2>
        </div>
        <label class="chat-scope">
          <span class="muted">Chủ đề:</span>
          <select id="chat-topic-select">
            <option value="">Toàn bộ bảo tàng</option>
            ${state.topics
              .map(
                (t) =>
                  `<option value="${escapeHtml(t.id)}" ${state.chatTopicId === t.id ? 'selected' : ''}>${escapeHtml(t.title)}</option>`
              )
              .join('')}
          </select>
        </label>
      </div>

      <div id="chat-messages" class="chat-messages"></div>

      <div class="chat-suggestions" id="chat-suggestions">
        ${suggestions
          .map((q) => `<button type="button" class="chip" data-suggest="${escapeHtml(q)}">${escapeHtml(q)}</button>`)
          .join('')}
      </div>

      <form id="chat-form" class="chat-form">
        <input id="chat-input" type="text" minlength="3" maxlength="500" placeholder="Nhập câu hỏi của bạn..." autocomplete="off" />
        <button id="chat-send" class="btn btn--copper" type="submit">${ICONS.send}<span>Gửi</span></button>
      </form>
    </div>
  `;

  document.getElementById('chat-topic-select').addEventListener('change', (e) => {
    state.chatTopicId = e.target.value;
  });

  document.getElementById('chat-suggestions').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-suggest]');
    if (!btn || state.chatLoading) return;
    sendChatQuestion(btn.dataset.suggest);
  });

  document.getElementById('chat-form').addEventListener('submit', (e) => {
    e.preventDefault();
    const input = document.getElementById('chat-input');
    const q = input.value.trim();
    if (q.length < 3 || state.chatLoading) return;
    input.value = '';
    sendChatQuestion(q);
  });

  paintMessages();
}

function paintMessages() {
  const box = document.getElementById('chat-messages');
  if (!box) return;
  box.innerHTML = state.messages
    .map((m, msgIdx) => {
      if (m.role === 'user') {
        return `<div class="bubble bubble--user">${escapeHtml(m.text)}</div>`;
      }
      // Deduplicate related topic cards by topic_id + title for a clean visitor view
      const uniqueSources = [];
      const seenKeys = new Map();
      for (const s of m.sources || []) {
        const key = `${s.topic_id}::${s.title}`;
        if (!seenKeys.has(key)) {
          const entry = { topic_id: s.topic_id, title: s.title, image_urls: [...(s.image_urls || [])] };
          seenKeys.set(key, entry);
          uniqueSources.push(entry);
        } else {
          const existing = seenKeys.get(key);
          for (const url of s.image_urls || []) {
            if (!existing.image_urls.includes(url)) existing.image_urls.push(url);
          }
        }
      }
      m._displaySources = uniqueSources;

      const sourcesHtml = uniqueSources.length
        ? `<div class="sources-list">
            ${uniqueSources
              .map(
                (s, srcIdx) => `
              <div class="source-card">
                <div class="source-card__top">
                  <span>${escapeHtml(s.title)}</span>
                  <a href="#/topics/${encodeURIComponent(s.topic_id)}">Xem chủ đề →</a>
                </div>
                ${
                  s.image_urls?.length
                    ? `<div class="source-thumbs">
                        ${s.image_urls
                          .slice(0, 4)
                          .map(
                            (url, imgIdx) =>
                              `<img src="${apiUrl(url)}" alt="${escapeHtml(s.title)}" data-chat-img="${msgIdx}:${srcIdx}:${imgIdx}" />`
                          )
                          .join('')}
                      </div>`
                    : ''
                }
              </div>`
              )
              .join('')}
          </div>`
        : '';
      return `<div class="bubble bubble--bot ${m.error ? 'bubble--error' : ''}">${formatBotText(m.text)}${sourcesHtml}</div>`;
    })
    .join('');

  if (state.chatLoading) {
    box.insertAdjacentHTML(
      'beforeend',
      `<div class="bubble bubble--bot muted typing-bubble">
        <span class="typing-dots" aria-hidden="true"><span></span><span></span><span></span></span>
        <span>Đang tra cứu tư liệu bảo tàng...</span>
      </div>`
    );
  }

  box.querySelectorAll('[data-chat-img]').forEach((img) => {
    img.addEventListener('click', () => {
      const [mIdx, sIdx, iIdx] = img.dataset.chatImg.split(':').map(Number);
      const src = state.messages[mIdx]?._displaySources?.[sIdx];
      if (!src) return;
      const items = src.image_urls.slice(0, 4).map((u) => ({
        url: apiUrl(u),
        caption: src.title,
      }));
      openLightbox(items, iIdx);
    });
  });

  box.scrollTop = box.scrollHeight;
}

async function sendChatQuestion(question) {
  state.messages.push({ role: 'user', text: question });
  state.chatLoading = true;
  paintMessages();

  try {
    const payload = { question };
    if (state.chatTopicId) payload.topic_id = state.chatTopicId;
    const res = await fetchJson('/api/v1/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    state.messages.push({
      role: 'bot',
      text: res.answer,
      sources: res.sources || [],
    });
  } catch (err) {
    const friendly =
      err.status === 503
        ? 'Trợ lý thuyết minh hiện đang tạm ngừng kết nối dịch vụ AI. Bạn có thể xem trực tiếp nội dung và hình ảnh tại từng khu trưng bày.'
        : err.message;
    state.messages.push({ role: 'bot', text: friendly, error: true, sources: [] });
  } finally {
    state.chatLoading = false;
    paintMessages();
  }
}

function renderQrPage() {
  setActiveNav('qr');
  const origin = window.location.origin;
  const demoTopicUrl = `${origin}/topics/TOPIC005`;
  const samples = [
    { label: 'Văn hóa Sa Huỳnh (TOPIC005)', value: `${origin}/topics/TOPIC005` },
    { label: 'Thành Điện Hải (TOPIC013)', value: `${origin}/topics/TOPIC013` },
    { label: 'Phan Châu Trinh (TOPIC014)', value: `${origin}/topics/TOPIC014` },
    { label: 'Mẹ Nhu & 7 dũng sĩ (TOPIC022)', value: `${origin}/topics/TOPIC022` },
  ];

  appEl.innerHTML = `
    <div class="qr-grid">
      <section class="qr-card">
        <div class="eyebrow">TRA CỨU NHANH</div>
        <h2>Mở chủ đề bằng mã QR</h2>
        <p class="muted small">
          Khi tham quan tại bảo tàng, bạn chỉ cần dùng camera điện thoại quét mã QR cạnh tủ trưng bày để mở thẳng phần thuyết minh. Bạn cũng có thể nhập hoặc chọn nhanh một mã bên dưới:
        </p>

        <form id="qr-form" class="qr-input-row">
          <input id="qr-value" type="text" placeholder="Nhập mã QR hoặc đường dẫn chủ đề..." value="${escapeHtml(demoTopicUrl)}" />
          <button class="btn btn--copper" type="submit">Mở chủ đề</button>
        </form>

        <div id="qr-status" class="small muted"></div>

        <div style="margin-top:18px">
          <div class="eyebrow" style="margin-bottom:8px">CHỦ ĐỀ NỔI BẬT</div>
          <div class="qr-samples">
            ${samples
              .map(
                (s) => `<button type="button" class="chip" data-qr-sample="${escapeHtml(s.value)}">${escapeHtml(s.label)}</button>`
              )
              .join('')}
          </div>
        </div>
      </section>

      <aside class="placard-demo">
        <span class="pill">Mã QR trưng bày</span>
        <h3 id="qr-live-title">Văn hóa Sa Huỳnh · TOPIC005</h3>
        <p class="muted small" style="margin:0">Quét mã này bằng camera điện thoại để xem trực tiếp trên trình duyệt:</p>
        <div class="qr-preview-box">
          <img id="qr-live-img" src="${qrImageUrl(demoTopicUrl)}" alt="Mã QR chủ đề" />
        </div>
        <p id="qr-live-label" class="muted small" style="margin:0;word-break:break-all">${escapeHtml(demoTopicUrl)}</p>
      </aside>
    </div>
  `;

  async function resolveAndOpen(rawValue) {
    const statusEl = document.getElementById('qr-status');
    statusEl.textContent = 'Đang tìm chủ đề tương ứng...';
    try {
      const data = await fetchJson(`/api/v1/qr/resolve?value=${encodeURIComponent(rawValue.trim())}`);
      if (data.kind === 'topic') {
        showToast(`Đã mở ${data.id}`);
        window.location.hash = `#/topics/${encodeURIComponent(data.id)}`;
      } else if (data.kind === 'exhibit') {
        const exhibit = await fetchJson(`/api/v1/exhibits/${encodeURIComponent(data.id)}`);
        showToast(`Đã mở ${data.id}`);
        window.location.hash = `#/topics/${encodeURIComponent(exhibit.topic_id)}`;
      }
    } catch (err) {
      statusEl.textContent = `Không tìm thấy mã phù hợp: ${err.message}`;
    }
  }

  const qrInput = document.getElementById('qr-value');
  qrInput.addEventListener('input', () => {
    const val = qrInput.value.trim() || demoTopicUrl;
    document.getElementById('qr-live-img').src = qrImageUrl(val);
    document.getElementById('qr-live-label').textContent = val;
  });

  document.getElementById('qr-form').addEventListener('submit', (e) => {
    e.preventDefault();
    if (qrInput.value.trim()) resolveAndOpen(qrInput.value);
  });

  document.querySelectorAll('[data-qr-sample]').forEach((btn) => {
    btn.addEventListener('click', () => {
      qrInput.value = btn.dataset.qrSample;
      document.getElementById('qr-live-title').textContent = btn.textContent;
      document.getElementById('qr-live-img').src = qrImageUrl(btn.dataset.qrSample);
      document.getElementById('qr-live-label').textContent = btn.dataset.qrSample;
      resolveAndOpen(btn.dataset.qrSample);
    });
  });
}

// ---------- Router ----------
function parseRoute() {
  const hash = window.location.hash.replace(/^#/, '');
  if (hash) {
    const m = hash.match(/^\/topics\/(TOPIC\d{3})\/?$/i);
    if (m) return { page: 'topic', id: m[1].toUpperCase() };
    if (hash.startsWith('/chat')) return { page: 'chat' };
    if (hash.startsWith('/qr')) return { page: 'qr' };
    return { page: 'home' };
  }
  const pathMatch = window.location.pathname.match(/^\/topics\/(TOPIC\d{3})\/?$/i);
  if (pathMatch) return { page: 'topic', id: pathMatch[1].toUpperCase() };
  return { page: 'home' };
}

function handleRoute() {
  const route = parseRoute();
  appEl.classList.remove('view-enter');
  void appEl.offsetWidth;
  appEl.classList.add('view-enter');
  updateScrollProgress();

  if (route.page === 'topic') {
    renderTopicDetail(route.id);
  } else if (route.page === 'chat') {
    renderChat();
  } else if (route.page === 'qr') {
    renderQrPage();
  } else {
    renderHome();
  }
}

window.addEventListener('hashchange', handleRoute);
window.addEventListener('DOMContentLoaded', handleRoute);
