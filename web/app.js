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
  compass: `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"/></svg>`,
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
  // Strip ALL internal RAG chunk citations (e.g. [DOC001_v1_001], [CUR_TOPIC005_01_v1_002], [TOPIC005]) case-insensitively
  const cleaned = String(str)
    .replace(/\s*\[(?:DOC|CUR_TOPIC|TOPIC)[A-Za-z0-9_,\s-]*\]/gi, '')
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

let heroRotationTimer = null;

function animateCountUp(el, target, duration = 900) {
  if (!el || !Number.isFinite(target)) return;
  if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
    el.textContent = String(target);
    return;
  }
  const start = performance.now();
  function tick(now) {
    const t = Math.min(1, (now - start) / duration);
    const eased = t === 1 ? 1 : 1 - Math.pow(2, -10 * t);
    el.textContent = String(Math.round(eased * target));
    if (t < 1) requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);
}

function attachCardSpotlight(container) {
  if (!container || window.matchMedia?.('(hover: none)').matches) return;
  container.querySelectorAll('.topic-card').forEach((card) => {
    card.addEventListener('pointermove', (e) => {
      const rect = card.getBoundingClientRect();
      card.style.setProperty('--mx', `${e.clientX - rect.left}px`);
      card.style.setProperty('--my', `${e.clientY - rect.top}px`);
    });
  });
}

// ---------- Views ----------
async function renderHome() {
  if (heroRotationTimer) {
    clearInterval(heroRotationTimer);
    heroRotationTimer = null;
  }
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

  const featuredSets = [
    ['TOPIC005', 'TOPIC013', 'TOPIC014'],
    ['TOPIC006', 'TOPIC011', 'TOPIC022'],
    ['TOPIC008', 'TOPIC027', 'TOPIC037'],
  ];
  let setIdx = 0;
  const featured = featuredSets[0]
    .map((id) => state.topics.find((t) => t.id === id))
    .filter(Boolean);

  appEl.innerHTML = `
    <section class="hero">
      <div class="hero__content">
        <span class="eyebrow eyebrow-live"><span class="live-dot" aria-hidden="true"></span><span>BẢO TÀNG ĐÀ NẴNG · TRIỂN LÃM SỐ</span></span>
        <h1 class="hero__title">Khám phá <em>di sản Đà Nẵng</em> theo cách của riêng bạn</h1>
        <p class="hero__desc">
          Tra cứu 38 chủ đề trưng bày, chiêm ngưỡng tư liệu ảnh gốc và trò chuyện cùng trợ lý thuyết minh ngay trong hành trình tham quan.
        </p>
        <div class="hero__actions">
          <a href="#/chat" class="btn btn--copper">${ICONS.spark}<span>Hỏi trợ lý thuyết minh</span></a>
          <a href="#/navigate" class="btn btn--outline">${ICONS.compass}<span>Chỉ đường bảo tàng</span></a>
          <a href="#/qr" class="btn btn--outline">${ICONS.qr}<span>Mở bằng mã QR</span></a>
        </div>
        <div class="hero__stats">
          <div class="stat-tile"><strong data-count-to="${state.groups.length}">0</strong><span>Nhóm trưng bày</span></div>
          <div class="stat-tile"><strong data-count-to="${state.topics.length}">0</strong><span>Chủ đề lịch sử</span></div>
          <div class="stat-tile"><strong data-count-to="236">0</strong><span>Ảnh tư liệu</span></div>
        </div>
      </div>

      <div class="hero__visual" id="hero-visual">
        ${
          featured[0]
            ? `<a class="hero__frame" href="#/topics/${featured[0].id}" data-hero-slot="0" data-hero-topic="${featured[0].id}">
                <div class="hero__frame-caption">${escapeHtml(featured[0].title)}</div>
              </a>`
            : ''
        }
        <div class="hero__stack">
          ${featured
            .slice(1, 3)
            .map(
              (t, idx) => `<a class="hero__frame" href="#/topics/${t.id}" data-hero-slot="${idx + 1}" data-hero-topic="${t.id}">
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

  // Animated count-up for hero stats
  document.querySelectorAll('[data-count-to]').forEach((el) => {
    animateCountUp(el, Number(el.dataset.countTo), 950);
  });

  // Load featured hero covers + living crossfade rotation every 7s
  function paintHeroSlot(el, topic) {
    if (!el || !topic) return;
    fetchCoverUrl(topic.id).then((url) => {
      if (!url || !document.body.contains(el)) return;
      el.classList.add('is-swapping');
      setTimeout(() => {
        if (!document.body.contains(el)) return;
        el.href = `#/topics/${topic.id}`;
        el.dataset.heroTopic = topic.id;
        let img = el.querySelector('img');
        if (!img) {
          img = document.createElement('img');
          el.insertBefore(img, el.firstChild);
        }
        img.src = url;
        img.alt = topic.title;
        const cap = el.querySelector('.hero__frame-caption');
        if (cap) cap.textContent = topic.title;
        requestAnimationFrame(() => el.classList.remove('is-swapping'));
      }, 240);
    });
  }

  document.querySelectorAll('[data-hero-topic]').forEach((frame) => {
    const topic = state.topics.find((t) => t.id === frame.dataset.heroTopic);
    if (topic) paintHeroSlot(frame, topic);
  });

  if (!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
    heroRotationTimer = setInterval(() => {
      if (!document.getElementById('hero-visual')) {
        clearInterval(heroRotationTimer);
        heroRotationTimer = null;
        return;
      }
      setIdx = (setIdx + 1) % featuredSets.length;
      const nextTopics = featuredSets[setIdx]
        .map((id) => state.topics.find((t) => t.id === id))
        .filter(Boolean);
      nextTopics.forEach((t, slot) => {
        const el = document.querySelector(`[data-hero-slot="${slot}"]`);
        if (el) paintHeroSlot(el, t);
      });
    }, 7000);
  }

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
          <span class="topic-card__tag">${String(t.catalog_number || i + 1).padStart(2, '0')}</span>
        </div>
        <div class="topic-card__body">
          <div class="topic-card__group">${escapeHtml(groupById.get(t.group_id) || '')}</div>
          <h3 class="topic-card__title">${escapeHtml(t.title)}</h3>
          <p class="topic-card__summary">${escapeHtml(t.summary || 'Đang cập nhật phần giới thiệu.')}</p>
          <div class="topic-card__footer">
            <span>Khám phá chuyên đề</span>
            ${ICONS.arrowRight}
          </div>
        </div>
      </a>`
    )
    .join('');

  observeCoverImages();
  observeReveals();
  attachCardSpotlight(grid);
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
          <a href="#/navigate?to_topic=${encodeURIComponent(topic.id)}" class="btn btn--outline btn--sm">${ICONS.compass}<span>Chỉ đường tới khu này</span></a>
          <button id="open-app-from-topic" class="btn btn--outline btn--sm" type="button">Cài Web / Mở ứng dụng</button>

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
    document.getElementById('open-app-from-topic')?.addEventListener('click', () => {
      document.getElementById('open-install-modal')?.click();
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
      return `<div class="bubble bubble--bot ${m.error ? 'bubble--error' : ''}"><div class="bot-badge">${ICONS.spark}<span>Trợ lý Bảo tàng</span></div><div>${formatBotText(m.text)}</div>${sourcesHtml}</div>`;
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
      } else if (data.kind === 'checkpoint') {
        showToast(`Đã xác định điểm mốc ${data.id}`);
        window.location.hash = `#/navigate?from=${encodeURIComponent(data.id)}`;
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

// ---------- Section 3.7: Checkpoint Navigation ----------
async function renderNavigate(params = {}) {
  setActiveNav('navigate');
  appEl.innerHTML = `<div class="state-box">Đang tải sơ đồ điểm mốc bảo tàng...</div>`;

  try {
    await ensureCatalog().catch(() => {});
    const cpData = await fetchJson('/api/v1/navigation/checkpoints');
    const checkpoints = cpData.items || [];
    const defaultFrom = params.from && checkpoints.some((c) => c.id === params.from) ? params.from : 'CP01';
    const defaultTopic = params.to_topic || '';
    const defaultTo = params.to && checkpoints.some((c) => c.id === params.to) ? params.to : 'CP04';

    appEl.innerHTML = `
      <div class="nav-layout">
        <section class="nav-card">
          <div class="eyebrow">SƠ ĐỒ & CHỈ ĐƯỜNG</div>
          <h2>Tìm lối đi trong bảo tàng</h2>
          <p class="muted small" style="margin-top:0">
            Chọn vị trí bạn đang đứng và khu vực hoặc chủ đề muốn đến để xem hướng dẫn di chuyển từng bước.
          </p>

          <form id="nav-form">
            <div class="field-group">
              <label for="nav-from">Điểm xuất phát (Vị trí của bạn)</label>
              <select id="nav-from" class="field-select">
                ${checkpoints
                  .map(
                    (c) =>
                      `<option value="${escapeHtml(c.id)}" ${c.id === defaultFrom ? 'selected' : ''}>${escapeHtml(c.floor)} — ${escapeHtml(c.name)}</option>`
                  )
                  .join('')}
              </select>
            </div>

            <div class="field-group">
              <label for="nav-to-topic">Đi tới Chủ đề trưng bày (tùy chọn)</label>
              <select id="nav-to-topic" class="field-select">
                <option value="">-- Chọn theo điểm mốc bên dưới --</option>
                ${state.topics
                  .map(
                    (t) =>
                      `<option value="${escapeHtml(t.id)}" ${t.id === defaultTopic ? 'selected' : ''}>${escapeHtml(t.title)}</option>`
                  )
                  .join('')}
              </select>
            </div>

            <div class="field-group" id="nav-to-cp-wrap">
              <label for="nav-to-cp">Hoặc chọn trực tiếp Khu / Điểm mốc</label>
              <select id="nav-to-cp" class="field-select">
                ${checkpoints
                  .map(
                    (c) =>
                      `<option value="${escapeHtml(c.id)}" ${c.id === defaultTo ? 'selected' : ''}>${escapeHtml(c.floor)} — ${escapeHtml(c.name)}</option>`
                  )
                  .join('')}
              </select>
            </div>

            <button class="btn btn--copper" type="submit" style="width:100%">${ICONS.compass}<span>Xem chỉ dẫn lộ trình</span></button>
          </form>

          <div class="disclaimer-box">
            <strong>Lưu ý phạm vi:</strong> ${escapeHtml(cpData.disclaimer)}
          </div>
        </section>

        <section class="nav-card">
          <div id="nav-route-output">
            <p class="muted">Đang tính toán lộ trình...</p>
          </div>

          <div style="margin-top:22px;padding-top:18px;border-top:1px solid var(--border)">
            <div class="eyebrow">CÁC ĐIỂM MỐC THEO TẦNG</div>
            <div class="floor-list">
              ${checkpoints
                .map(
                  (c) => `
                <button type="button" class="cp-chip" data-pick-cp="${escapeHtml(c.id)}">
                  <span class="pill">${escapeHtml(c.floor)} · ${escapeHtml(c.id)}</span>
                  <strong>${escapeHtml(c.name)}</strong>
                  <span>${escapeHtml(c.zone)}</span>
                </button>`
                )
                .join('')}
            </div>
          </div>
        </section>
      </div>
    `;

    const fromEl = document.getElementById('nav-from');
    const topicEl = document.getElementById('nav-to-topic');
    const cpEl = document.getElementById('nav-to-cp');
    const outEl = document.getElementById('nav-route-output');

    async function loadRoute() {
      const fromId = fromEl.value;
      const toTopic = topicEl.value;
      const toCp = cpEl.value;
      const qs = toTopic
        ? `from_id=${encodeURIComponent(fromId)}&to_topic_id=${encodeURIComponent(toTopic)}`
        : `from_id=${encodeURIComponent(fromId)}&to_id=${encodeURIComponent(toCp)}`;

      outEl.innerHTML = `<p class="muted">Đang tìm tuyến ngắn nhất...</p>`;
      try {
        const route = await fetchJson(`/api/v1/navigation/route?${qs}`);
        const minsText =
          route.estimated_seconds === 0
            ? 'Đã tới nơi'
            : route.estimated_seconds < 60
              ? `~${route.estimated_seconds} giây đi bộ`
              : `~${Math.max(1, Math.round(route.estimated_seconds / 60))} phút đi bộ`;
        const targetTopicObj = route.to_topic_id ? state.topics.find((t) => t.id === route.to_topic_id) : null;

        outEl.innerHTML = `
          <div class="route-summary">
            <div>
              <div class="eyebrow">LỘ TRÌNH ĐỀ XUẤT</div>
              <h3 style="margin:4px 0 0;font-family:var(--font-serif);font-size:1.45rem;color:var(--copper-bright)">
                ${escapeHtml(route.from_checkpoint.floor)} → ${escapeHtml(route.to_checkpoint.floor)}
              </h3>
              ${
                targetTopicObj
                  ? `<div class="small muted" style="margin-top:4px">Đích đến: <strong style="color:var(--text)">${escapeHtml(targetTopicObj.title)}</strong> (${escapeHtml(route.to_checkpoint.name)})</div>`
                  : `<div class="small muted" style="margin-top:4px">Đích đến: <strong style="color:var(--text)">${escapeHtml(route.to_checkpoint.name)}</strong></div>`
              }
            </div>
            <span class="pill">${escapeHtml(minsText)}</span>
          </div>

          <div class="route-timeline">
            ${route.steps
              .map(
                (st, idx) => `
              <div class="route-step" style="animation-delay:${idx * 65}ms">
                <div class="route-step__head">
                  <span>BƯỚC ${st.step} · ${escapeHtml(st.floor)}</span>
                  ${st.estimated_seconds ? `<span>~${st.estimated_seconds}s</span>` : ''}
                </div>
                <p>${escapeHtml(st.instruction)}</p>
              </div>`
              )
              .join('')}
          </div>

          ${
            targetTopicObj
              ? `<div style="margin-top:16px">
                  <a href="#/topics/${encodeURIComponent(targetTopicObj.id)}" class="btn btn--outline btn--sm">Mở trang thuyết minh chủ đề →</a>
                </div>`
              : ''
          }
        `;
      } catch (err) {
        outEl.innerHTML = `<div class="state-box">Không thể tính lộ trình: ${escapeHtml(err.message)}</div>`;
      }
    }

    document.getElementById('nav-form').addEventListener('submit', (e) => {
      e.preventDefault();
      loadRoute();
    });
    fromEl.addEventListener('change', loadRoute);
    topicEl.addEventListener('change', loadRoute);
    cpEl.addEventListener('change', () => {
      topicEl.value = '';
      loadRoute();
    });

    document.querySelectorAll('[data-pick-cp]').forEach((btn) => {
      btn.addEventListener('click', () => {
        topicEl.value = '';
        cpEl.value = btn.dataset.pickCp;
        loadRoute();
      });
    });

    await loadRoute();
  } catch (err) {
    appEl.innerHTML = `<div class="state-box">Không tải được sơ đồ chỉ đường: ${escapeHtml(err.message)}</div>`;
  }
}

// ---------- Section 3.6: Minimal Admin & Audit Console (/admin) ----------
async function renderAdmin() {
  setActiveNav('');
  let adminKey = sessionStorage.getItem('museo_admin_key') || '';
  let adminActor = sessionStorage.getItem('museo_admin_actor') || 'Quản trị viên';
  let activeTab = 'overview';

  function adminHeaders(extra = {}) {
    return {
      'X-Admin-Key': adminKey,
      'X-Admin-Actor': encodeURIComponent(adminActor),
      'X-Admin-Source': 'admin_web_console',
      ...extra,
    };
  }

  async function adminFetch(path, options = {}) {
    const headers = adminHeaders(options.headers || {});
    return fetchJson(path, { ...options, headers });
  }

  function paintLogin(errorMsg = '') {
    appEl.innerHTML = `
      <div class="admin-card" style="max-width:480px;margin:24px auto">
        <div class="eyebrow">QUẢN TRỊ NỘI DUNG (MỤC 3.6)</div>
        <h2>Đăng nhập trang Admin</h2>
        <p class="muted small">
          Khóa quản trị (<code>ADMIN_API_KEY</code>) chỉ lưu tạm trong phiên trình duyệt hiện tại, không lưu trong mã nguồn hay Git.
        </p>
        ${errorMsg ? `<div class="bubble bubble--error" style="max-width:100%;margin-bottom:14px">${escapeHtml(errorMsg)}</div>` : ''}
        <form id="admin-login-form">
          <div class="field-group">
            <label for="adm-actor">Tên người biên tập (ghi vào Audit Log)</label>
            <input id="adm-actor" class="field-input" type="text" required value="${escapeHtml(adminActor)}" placeholder="VD: Bùi Đoàn Anh Khoa" />
          </div>
          <div class="field-group">
            <label for="adm-key">Khóa quản trị (X-Admin-Key)</label>
            <input id="adm-key" class="field-input" type="password" required placeholder="Nhập ADMIN_API_KEY trên server..." autocomplete="off" />
          </div>
          <button class="btn btn--copper" type="submit" style="width:100%">Xác thực & Mở bảng quản trị</button>
        </form>
      </div>
    `;
    document.getElementById('admin-login-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      adminActor = document.getElementById('adm-actor').value.trim() || 'Quản trị viên';
      adminKey = document.getElementById('adm-key').value.trim();
      try {
        await adminFetch('/api/v1/admin/overview');
        sessionStorage.setItem('museo_admin_key', adminKey);
        sessionStorage.setItem('museo_admin_actor', adminActor);
        showToast('Đăng nhập quản trị thành công!');
        paintDashboard();
      } catch (err) {
        adminKey = '';
        paintLogin(err.message || 'Khóa quản trị không hợp lệ hoặc chưa cấu hình ADMIN_API_KEY trên server.');
      }
    });
  }

  async function paintDashboard() {
    appEl.innerHTML = `
      <div class="admin-card">
        <div class="back-row" style="margin-bottom:14px">
          <div>
            <div class="eyebrow">QUẢN TRỊ & KIỂM DUYỆT BẢO TÀNG</div>
            <h2 style="margin:4px 0 0">Bảng điều khiển Admin</h2>
          </div>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
            <span class="pill">Biên tập: ${escapeHtml(adminActor)}</span>
            <button id="admin-logout" class="btn btn--outline btn--xs" type="button">Đăng xuất</button>
          </div>
        </div>

        <div class="admin-tabs">
          <button class="chip ${activeTab === 'overview' ? 'active' : ''}" data-atab="overview" type="button">Tổng quan & RAG</button>
          <button class="chip ${activeTab === 'topics' ? 'active' : ''}" data-atab="topics" type="button">Chủ đề (38)</button>
          <button class="chip ${activeTab === 'exhibits' ? 'active' : ''}" data-atab="exhibits" type="button">Hiện vật (Exhibits)</button>
          <button class="chip ${activeTab === 'audit' ? 'active' : ''}" data-atab="audit" type="button">Nhật ký chỉnh sửa (Audit)</button>
        </div>

        <div id="admin-body"><p class="muted">Đang tải dữ liệu...</p></div>
      </div>
    `;

    document.getElementById('admin-logout').addEventListener('click', () => {
      sessionStorage.removeItem('museo_admin_key');
      adminKey = '';
      showToast('Đã đăng xuất phiên quản trị');
      paintLogin();
    });

    document.querySelectorAll('[data-atab]').forEach((btn) => {
      btn.addEventListener('click', () => {
        activeTab = btn.dataset.atab;
        paintDashboard();
      });
    });

    const bodyEl = document.getElementById('admin-body');

    try {
      if (activeTab === 'overview') {
        const ov = await adminFetch('/api/v1/admin/overview');
        const rag = ov.rag_index || {};
        const ragOk = rag.status === 'ok' && rag.hash_match;
        bodyEl.innerHTML = `
          <div class="admin-stats">
            <div class="stat-tile"><strong>${ov.topics.total}</strong><span>Chủ đề (verified: ${ov.topics.by_status.verified || 0}, chờ duyệt: ${ov.topics.by_status.needs_review || 0})</span></div>
            <div class="stat-tile"><strong>${ov.assets.total}</strong><span>Ảnh hiện vật (verified: ${ov.assets.by_status.verified || 0})</span></div>
            <div class="stat-tile"><strong>${ov.exhibits.total}</strong><span>Hiện vật quản trị (đang hiển thị: ${ov.exhibits.published})</span></div>
            <div class="stat-tile"><strong>${ov.audit_logs_total}</strong><span>Bản ghi Nhật ký Audit</span></div>
          </div>

          <div class="admin-row">
            <div class="admin-row__top">
              <strong>Kiểm tra tính toàn vẹn chỉ mục RAG (Mục 3.8)</strong>
              <span class="status-badge ${ragOk ? 'status-badge--ok' : 'status-badge--warn'}">${ragOk ? 'Khớp SHA-256 · Sẵn sàng' : 'Cần kiểm tra'}</span>
            </div>
            <div class="small muted">
              Phạm vi: <strong>${escapeHtml(rag.scope || 'verified')}</strong> ·
              Đoạn đã duyệt: <strong>${rag.chunks || 0}</strong> ·
              Vector embeddings: <strong>${rag.vectors || 0}</strong> ·
              SHA-256 prefix: <code>${escapeHtml(rag.source_sha256_prefix || 'N/A')}</code>
            </div>
          </div>
        `;
      } else if (activeTab === 'topics') {
        const data = await adminFetch('/api/v1/admin/topics?limit=50&offset=0');
        bodyEl.innerHTML = `
          <div class="admin-list">
            ${(data.items || [])
              .map(
                (t) => `
              <div class="admin-row" data-adm-topic="${escapeHtml(t.id)}">
                <div class="admin-row__top">
                  <strong>${escapeHtml(t.id)} — ${escapeHtml(t.title)}</strong>
                  <span class="status-badge ${t.review_status === 'verified' ? 'status-badge--ok' : 'status-badge--warn'}">${escapeHtml(t.review_status)}</span>
                </div>
                <textarea class="field-textarea" data-t-summary>${escapeHtml(t.summary)}</textarea>
                <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
                  <select class="field-select" style="width:auto" data-t-status>
                    <option value="needs_review" ${t.review_status === 'needs_review' ? 'selected' : ''}>needs_review</option>
                    <option value="verified" ${t.review_status === 'verified' ? 'selected' : ''}>verified</option>
                  </select>
                  <button class="btn btn--outline btn--xs" data-save-topic type="button">Lưu & Ghi Audit</button>
                </div>
              </div>`
              )
              .join('')}
          </div>
        `;
        bodyEl.querySelectorAll('[data-save-topic]').forEach((btn) => {
          btn.addEventListener('click', async () => {
            const row = btn.closest('[data-adm-topic]');
            const tid = row.dataset.admTopic;
            const summary = row.querySelector('[data-t-summary]').value.trim();
            const review_status = row.querySelector('[data-t-status]').value;
            try {
              await adminFetch(`/api/v1/admin/topics/${encodeURIComponent(tid)}`, {
                method: 'PATCH',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ summary, review_status }),
              });
              showToast(`Đã cập nhật ${tid} và ghi nhật ký Audit!`);
              paintDashboard();
            } catch (err) {
              showToast(`Lỗi: ${err.message}`);
            }
          });
        });
      } else if (activeTab === 'exhibits') {
        await ensureCatalog().catch(() => {});
        const data = await adminFetch('/api/v1/admin/exhibits?limit=50&offset=0');
        bodyEl.innerHTML = `
          <form id="create-exhibit-form" class="admin-row" style="margin-bottom:16px">
            <strong>Thêm hiện vật mới (Exhibit)</strong>
            <div class="admin-form-grid">
              <input class="field-input" id="ex-id" required placeholder="Mã (VD: EX001)" pattern="^[A-Z][A-Z0-9_-]{1,63}$" />
              <select class="field-select" id="ex-topic">
                ${state.topics.map((t) => `<option value="${escapeHtml(t.id)}">${escapeHtml(t.id)} — ${escapeHtml(t.title)}</option>`).join('')}
              </select>
              <input class="field-input" id="ex-name" required placeholder="Tên hiện vật (VD: Mặt ngói Kala thế kỷ VIII)" />
              <input class="field-input" id="ex-floor" placeholder="Tầng / Khu (VD: Tầng 2 - Nhóm 2)" />
            </div>
            <textarea class="field-textarea" id="ex-desc" required placeholder="Mô tả hiện vật đã xác minh..."></textarea>
            <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap">
              <select class="field-select" id="ex-status" style="width:auto">
                <option value="verified">verified (Đã kiểm duyệt)</option>
                <option value="needs_review">needs_review (Chờ duyệt)</option>
              </select>
              <label class="small" style="display:inline-flex;gap:6px;align-items:center">
                <input type="checkbox" id="ex-pub" checked /> Xuất bản công khai (chỉ bật khi verified)
              </label>
              <button class="btn btn--copper btn--sm" type="submit">Tạo hiện vật & Ghi Audit</button>
            </div>
          </form>

          <div class="admin-list">
            ${
              (data.items || []).length
                ? data.items
                    .map(
                      (ex) => `
                <div class="admin-row">
                  <div class="admin-row__top">
                    <strong>${escapeHtml(ex.id)} — ${escapeHtml(ex.name)}</strong>
                    <div style="display:flex;gap:6px">
                      <span class="status-badge ${ex.review_status === 'verified' ? 'status-badge--ok' : 'status-badge--warn'}">${escapeHtml(ex.review_status)}</span>
                      <span class="pill">${ex.is_published ? 'Đang hiển thị' : 'Nháp'}</span>
                    </div>
                  </div>
                  <div class="small muted">Chủ đề: ${escapeHtml(ex.topic_id)} ${ex.floor ? `· ${escapeHtml(ex.floor)}` : ''} · QR: <code>${escapeHtml(ex.qr_payload)}</code></div>
                  <p class="small" style="margin:0;color:var(--text-soft)">${escapeHtml(ex.description)}</p>
                </div>`
                    )
                    .join('')
                : `<p class="muted small">Chưa có bản ghi hiện vật riêng nào. Bạn có thể tạo thử ngay ở khung phía trên để demo quản trị và Audit Log.</p>`
            }
          </div>
        `;
        document.getElementById('create-exhibit-form').addEventListener('submit', async (e) => {
          e.preventDefault();
          const review_status = document.getElementById('ex-status').value;
          const is_published = review_status === 'verified' && document.getElementById('ex-pub').checked;
          const payload = {
            id: document.getElementById('ex-id').value.trim().toUpperCase(),
            topic_id: document.getElementById('ex-topic').value,
            name: document.getElementById('ex-name').value.trim(),
            description: document.getElementById('ex-desc').value.trim(),
            floor: document.getElementById('ex-floor').value.trim() || null,
            review_status,
            is_published,
            asset_ids: [],
          };
          try {
            await adminFetch('/api/v1/admin/exhibits', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify(payload),
            });
            showToast(`Đã tạo ${payload.id} và ghi nhật ký Audit!`);
            paintDashboard();
          } catch (err) {
            showToast(`Lỗi: ${err.message}`);
          }
        });
      } else if (activeTab === 'audit') {
        const data = await adminFetch('/api/v1/admin/audit-logs?limit=50&offset=0');
        bodyEl.innerHTML = `
          <div class="admin-list">
            ${
              (data.items || []).length
                ? data.items
                    .map(
                      (log) => `
                <div class="admin-row">
                  <div class="admin-row__top">
                    <strong>[${escapeHtml(log.action.toUpperCase())}] ${escapeHtml(log.entity_type)} · ${escapeHtml(log.entity_id)} (v${log.version})</strong>
                    <span class="small muted">${new Date(log.created_at).toLocaleString('vi-VN')}</span>
                  </div>
                  <div class="small muted">Người thực hiện: <strong style="color:var(--copper-bright)">${escapeHtml(log.actor)}</strong> · Nguồn: <code>${escapeHtml(log.source)}</code></div>
                  <div class="small" style="color:var(--text-soft)">${escapeHtml(log.summary)}</div>
                </div>`
                    )
                    .join('')
                : `<p class="muted small">Chưa có thao tác biên tập nào được ghi nhận.</p>`
            }
          </div>
        `;
      }
    } catch (err) {
      if (err.status === 401 || err.status === 503) {
        sessionStorage.removeItem('museo_admin_key');
        adminKey = '';
        paintLogin(err.message);
      } else {
        bodyEl.innerHTML = `<div class="state-box">Lỗi tải dữ liệu quản trị: ${escapeHtml(err.message)}</div>`;
      }
    }
  }

  if (!adminKey) {
    paintLogin();
  } else {
    paintDashboard();
  }
}

// ---------- Router ----------
function parseQueryParams(str = '') {
  const out = {};
  const qIndex = str.indexOf('?');
  if (qIndex === -1) return out;
  const sp = new URLSearchParams(str.slice(qIndex + 1));
  for (const [k, v] of sp.entries()) out[k] = v;
  return out;
}

function parseRoute() {
  const hash = window.location.hash.replace(/^#/, '');
  if (hash) {
    const cleanPath = hash.split('?')[0];
    const params = parseQueryParams(hash);
    const m = cleanPath.match(/^\/topics\/(TOPIC\d{3})\/?$/i);
    if (m) return { page: 'topic', id: m[1].toUpperCase(), params };
    if (cleanPath.startsWith('/navigate')) return { page: 'navigate', params };
    if (cleanPath.startsWith('/admin')) return { page: 'admin', params };
    if (cleanPath.startsWith('/chat')) return { page: 'chat', params };
    if (cleanPath.startsWith('/qr')) return { page: 'qr', params };
    return { page: 'home', params };
  }
  const path = window.location.pathname;
  const params = parseQueryParams(window.location.search);
  const pathMatch = path.match(/^\/topics\/(TOPIC\d{3})\/?$/i);
  if (pathMatch) return { page: 'topic', id: pathMatch[1].toUpperCase(), params };
  if (path.startsWith('/navigate')) return { page: 'navigate', params };
  if (path.startsWith('/admin')) return { page: 'admin', params };
  return { page: 'home', params };
}

function handleRoute() {
  const route = parseRoute();
  appEl.classList.remove('view-enter');
  void appEl.offsetWidth;
  appEl.classList.add('view-enter');
  updateScrollProgress();

  if (route.page === 'topic') {
    renderTopicDetail(route.id);
  } else if (route.page === 'navigate') {
    renderNavigate(route.params);
  } else if (route.page === 'admin') {
    renderAdmin();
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
