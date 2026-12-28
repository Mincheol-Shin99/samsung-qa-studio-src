/* ==========================================================================
   Samsung QA Studio — Scenario Workspace, Dashboard, Kanban & Run Detail JS
   ========================================================================== */

let WS_STATE = {
  folders: [],
  scenarios: [],
  collections: [],
  bugs: [],
  selectedScenarioId: '',
  selectedFolderId: '',
  defectScopeMode: 'scenario', // 'scenario' | 'folder'
  runDetailCache: {},
  latestRunByScn: {},
  quickUrlMode: false,
  collapsedFolders: new Set(),
  scnGrassMode: 'run',      // 'run' | 'daily'
  dashGrassMode: 'run',     // 'run' | 'daily'
  histGrassMode: 'run',     // 'run' | 'daily'
  dashDays: 30,
  dashRunType: 'all',
  dashData: null,
  expandedDashGroups: new Set(),
  kanbanQuickFilter: 'all', // 'all' | 'mine' | 'unassigned' | 'nojira'
  kanbanScnFilter: 'all',
  kanbanPrioFilter: 'all',
  kanbanDeviceFilter: 'all', // 'all' | 'desktop' | 'mobile'
  scnBugGroupMode: 'status',
  scnBugQuickFilter: 'all',  // 'all' | 'mine' | 'unassigned' | 'overdue' | 'unverified' | 'p0p1'
  scnDeviceFilter: 'all',    // 'all' | 'desktop' | 'mobile'
  scnBugSortMode: 'recent',  // 'recent' | 'priority' | 'unverified' | 'oldest'
  scnTriageTab: 'all',       // 'all' | 'backlog' | 'open' | 'resolved' | 'closed'
  scnSelectedBugId: '',
  globalTriageTab: 'all',    // 'all' | 'backlog' | 'open' | 'resolved' | 'closed'
  globalSelectedBugId: '',
  globalInspectorViewMode: 'split', // 'split' | 'board'
  queueScrollTop: { scn: 0, global: 0, folderTree: 0 },
  nextFallbackBugId: { scn: '', global: '' },
  pendingNotBugId: '',
  openBugCardMenuId: '',
  draggingBugId: '',
  activeBugModalId: '',
  activeRunDetail: null,
  activeRunSubTab: 'summary',
  editingScnPriority: 'Medium',
  editingScnDevice: 'desktop',
  editingScnHeadless: true,
  editingScnConc: 2,
};

function wsFormatDuration(sec) {
  const s = Math.max(1, Math.round(Number(sec || 0)));
  if (s < 60) return `${s}초`;
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return rem > 0 ? `${m}분 ${rem}초` : `${m}분`;
}

function wsRelativeTime(tsStr) {
  if (!tsStr) return '-';
  try {
    const dt = new Date(String(tsStr).replace(' ', 'T'));
    if (isNaN(dt.getTime())) return tsStr;
    const diffSec = Math.floor((Date.now() - dt.getTime()) / 1000);
    if (diffSec < 60) return '방금 전';
    if (diffSec < 3600) return `${Math.floor(diffSec / 60)}분 전`;
    if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}시간 전`;
    return `${Math.floor(diffSec / 86400)}일 전`;
  } catch (e) {
    return tsStr;
  }
}

function wsNormalizeScnPriority(prio) {
  const raw = String(prio || 'Medium').trim();
  const map = {
    P0: 'Critical',
    CRITICAL: 'Critical',
    P1: 'High',
    HIGH: 'High',
    P2: 'Medium',
    MEDIUM: 'Medium',
    P3: 'Low',
    P4: 'Low',
    LOW: 'Low',
  };
  return map[raw.toUpperCase()] || 'Medium';
}

function wsPrioDots(prio) {
  const p = wsNormalizeScnPriority(prio);
  const dots = { Critical: '••••', High: '•••', Medium: '••', Low: '•' }[p] ?? '••';
  return `${dots ? `<span style="letter-spacing:1px; opacity:0.75; margin-right:3px;">${dots}</span>` : ''}${p}`;
}

// ==========================================================================
// 0. Native Custom Input Modal (Replaces window.prompt blocked in Electron)
// ==========================================================================
let _ssqPromptResolver = null;

function ensureSsqInputModalDom() {
  let el = document.getElementById('ssqCustomPromptModal');
  if (el) return el;
  el = document.createElement('div');
  el.id = 'ssqCustomPromptModal';
  el.className = 'modal-backdrop';
  el.style.zIndex = '10050';
  el.onclick = (e) => { if (e.target === el) closeSsqInputModal(null); };
  el.innerHTML = `
    <div class="modal-box" style="max-width:380px; padding:20px 22px; background:#1b1f27; border:1px solid #2b313e; border-radius:12px; box-shadow:0 22px 50px rgba(0,0,0,0.68);">
      <div id="ssqPromptTitle" style="font-size:15px; font-weight:800; color:var(--text);">새 폴더</div>
      <div id="ssqPromptSubtitle" style="font-size:12px; color:var(--text-muted); margin:4px 0 14px 0;">폴더 이름을 입력하세요.</div>
      <div style="margin-bottom:16px;">
        <label id="ssqPromptLabel" class="field-label" style="font-size:11.5px; margin-bottom:6px;">폴더 이름</label>
        <input type="text" id="ssqPromptInput" placeholder="폴더 이름" style="padding:9px 12px; font-size:12.5px; background:#13161c; border:1px solid #282f3c; border-radius:7px; width:100%;">
      </div>
      <div style="display:flex; justify-content:flex-end; gap:8px;">
        <button type="button" class="ws-btn" style="padding:7px 14px;" onclick="closeSsqInputModal(null)">취소</button>
        <button type="button" class="ws-btn primary-blue" id="ssqPromptConfirmBtn" style="padding:7px 16px;" onclick="confirmSsqInputModal()">확인</button>
      </div>
    </div>
  `;
  document.body.appendChild(el);
  const inp = el.querySelector('#ssqPromptInput');
  inp.addEventListener('keydown', (ev) => {
    if (ev.key === 'Enter') { ev.preventDefault(); confirmSsqInputModal(); }
    if (ev.key === 'Escape') { ev.preventDefault(); closeSsqInputModal(null); }
  });
  return el;
}

function openSsqInputModal(opts = {}) {
  const modal = ensureSsqInputModalDom();
  document.getElementById('ssqPromptTitle').innerText = opts.title || '입력';
  document.getElementById('ssqPromptSubtitle').innerText = opts.subtitle || '';
  document.getElementById('ssqPromptLabel').innerText = opts.label || '항목 이름';
  const inp = document.getElementById('ssqPromptInput');
  inp.placeholder = opts.placeholder || '';
  inp.value = opts.defaultValue ?? '';
  document.getElementById('ssqPromptConfirmBtn').innerText = opts.confirmText || '확인';
  modal.style.display = 'flex';
  setTimeout(() => { inp.focus(); inp.select(); }, 30);
  return new Promise((resolve) => {
    _ssqPromptResolver = resolve;
  });
}

function confirmSsqInputModal() {
  const inp = document.getElementById('ssqPromptInput');
  closeSsqInputModal(inp ? inp.value : '');
}

function closeSsqInputModal(val) {
  const modal = document.getElementById('ssqCustomPromptModal');
  if (modal) modal.style.display = 'none';
  if (_ssqPromptResolver) {
    const fn = _ssqPromptResolver;
    _ssqPromptResolver = null;
    fn(val);
  }
}

// ==========================================================================
// 1. Bootstrap & Sync Workspace State
// ==========================================================================
async function loadWorkspaceBootstrap(preserveSelection = true) {
  try {
    const r = await fetch('/api/ws/bootstrap');
    const data = await r.json();
    if (data.status !== 'success') return;
    WS_STATE.folders = data.folders || [];
    WS_STATE.scenarios = data.scenarios || [];
    WS_STATE.collections = data.collections || [];
    WS_STATE.bugs = data.bugs || [];

    // Update Kanban sidebar badge (distinguish confirmed real bugs vs backlog)
    const confirmedOpenCnt = WS_STATE.bugs.filter(b => b.status === 'open').length;
    const backlogAllCnt = WS_STATE.bugs.filter(b => b.status === 'backlog').length;
    const activeAllCnt = confirmedOpenCnt + backlogAllCnt;
    const kbBadge = document.getElementById('navKanbanBadge');
    if (kbBadge) {
      kbBadge.innerText = activeAllCnt;
      kbBadge.style.display = activeAllCnt > 0 ? 'inline-block' : 'none';
      kbBadge.style.background = confirmedOpenCnt > 0 ? 'rgba(239, 68, 68, 0.2)' : '';
      kbBadge.style.color = confirmedOpenCnt > 0 ? '#f87171' : '';
      kbBadge.title = `실제 버그(아직 있음) ${confirmedOpenCnt}건 · 미확인 백로그 ${backlogAllCnt}건`;
    }

    if (!preserveSelection || (!WS_STATE.selectedScenarioId && !WS_STATE.quickUrlMode)) {
      if (WS_STATE.scenarios.length > 0) {
        WS_STATE.selectedScenarioId = WS_STATE.scenarios[0].id;
      } else {
        WS_STATE.quickUrlMode = true;
      }
    } else if (WS_STATE.selectedScenarioId && !WS_STATE.scenarios.some(s => s.id === WS_STATE.selectedScenarioId)) {
      WS_STATE.selectedScenarioId = WS_STATE.scenarios[0] ? WS_STATE.scenarios[0].id : '';
      WS_STATE.quickUrlMode = !WS_STATE.selectedScenarioId;
    }

    renderScenarioFolderTree();
    renderScenarioWorkspaceView();
    if (currentActiveTabId === 'tabCollections') renderCollectionsTab();
    if (currentActiveTabId === 'tabKanban') renderKanbanBoard();
    if (currentActiveTabId === 'tabDashboard') loadProjectDashboard();
  } catch (e) {
    console.warn('[WS] Bootstrap error:', e);
  }
}

// ==========================================================================
// 2. Custom Folder Tree & Scenario Explorer (Left Pane of Scenario Tab)
// ==========================================================================
function renderScenarioFolderTree() {
  const treeEl = document.getElementById('wsFolderTreeWrap');
  if (!treeEl) return;

  const scns = WS_STATE.scenarios || [];
  const folders = WS_STATE.folders || [];
  const favScns = scns.filter(s => s.favorite);

  const renderScnRow = (s) => {
    const isSel = (!WS_STATE.quickUrlMode && WS_STATE.selectedScenarioId === s.id);
    const bc = s.bug_counts || { backlog: 0, open: 0 };
    let bugBadges = '';
    if (bc.open > 0) bugBadges += `<span class="tree-bug-dot" title="실제 버그 확정 (아직 있음) ${bc.open}건">● ${bc.open}</span>`;
    if (bc.backlog > 0) bugBadges += `<span class="tree-bug-dot backlog" title="미확인 발견 (백로그) ${bc.backlog}건">● ${bc.backlog}</span>`;

    return `
      <div class="tree-scn-item ${isSel ? 'active' : ''}" onclick="selectScenarioWorkspace('${escapeHtml(s.id)}')">
        <span style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap; flex:1;">
          <i class="fa-regular fa-file-lines" style="opacity:0.7; margin-right:6px; font-size:11px;"></i>${escapeHtml(s.name)}
        </span>
        <span style="display:inline-flex; gap:5px; align-items:center;">${bugBadges}</span>
      </div>
    `;
  };

  const isAllFolderSel = (!WS_STATE.quickUrlMode && WS_STATE.defectScopeMode === 'folder' && WS_STATE.selectedFolderId === '__all__');
  let html = `
    <div class="tree-folder-header" style="${isAllFolderSel ? 'background:rgba(59,130,246,0.14); color:#eff6ff;' : ''}" onclick="selectQaFolderScope('__all__')">
      <span><i class="fa-solid fa-inbox" style="color:#8b94a5; margin-right:6px;"></i>전체</span>
      <span style="font-size:11px; color:var(--text-muted); font-weight:600;">${scns.length}</span>
    </div>
  `;

  // Favorites Group
  const favCollapsed = WS_STATE.collapsedFolders.has('__fav__');
  const isFavFolderSel = (!WS_STATE.quickUrlMode && WS_STATE.defectScopeMode === 'folder' && WS_STATE.selectedFolderId === '__fav__');
  html += `
    <div class="tree-folder-header" style="${isFavFolderSel ? 'background:rgba(59,130,246,0.14); color:#eff6ff;' : ''}" onclick="selectQaFolderScope('__fav__')">
      <span>
        <i class="fa-solid fa-chevron-${favCollapsed ? 'right' : 'down'}" onclick="event.stopPropagation(); toggleFolderCollapse('__fav__');" style="font-size:9px; width:14px; padding:2px 0; color:var(--text-muted);"></i>
        <i class="fa-solid fa-star" style="color:#c69026; margin-right:5px; font-size:11px;"></i>나의 즐겨찾기
      </span>
      <span style="font-size:11px; color:var(--text-muted);">${favScns.length}</span>
    </div>
    <div style="display:${favCollapsed ? 'none' : 'flex'}; flex-direction:column; gap:2px; margin-bottom:4px;">
      ${favScns.length > 0 ? favScns.map(renderScnRow).join('') : '<div style="padding:3px 0 3px 22px; font-size:11px; color:var(--text-muted);">즐겨찾기 없음</div>'}
    </div>
  `;

  // User-Created Custom QA Folders (e.g. MKTPD 테스트, PD 테스트, PCD, Explore ...)
  folders.forEach(f => {
    const fScns = scns.filter(s => s.folder_id === f.id);
    const isCol = WS_STATE.collapsedFolders.has(f.id);
    const isFolderSel = (!WS_STATE.quickUrlMode && WS_STATE.defectScopeMode === 'folder' && WS_STATE.selectedFolderId === f.id);
    html += `
      <div class="tree-folder-header" style="${isFolderSel ? 'background:rgba(59,130,246,0.14); color:#eff6ff;' : ''}" onclick="selectQaFolderScope('${escapeHtml(f.id)}')">
        <span style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap; flex:1;">
          <i class="fa-solid fa-chevron-${isCol ? 'right' : 'down'}" onclick="event.stopPropagation(); toggleFolderCollapse('${escapeHtml(f.id)}');" style="font-size:9px; width:14px; padding:2px 0; color:var(--text-muted);"></i>
          <i class="fa-solid fa-folder${isCol ? '' : '-open'}" style="color:#c69026; margin-right:5px; font-size:11.5px;"></i>${escapeHtml(f.name)}
        </span>
        <span style="display:inline-flex; align-items:center; gap:5px;">
          <span class="tree-folder-actions" onclick="event.stopPropagation();">
            <button type="button" class="tb-icon-btn" style="padding:1px 4px; font-size:10px;" title="이 폴더에 시나리오 추가" onclick="openScenarioCreatorModal('', '${escapeHtml(f.id)}')"><i class="fa-solid fa-plus"></i></button>
            <button type="button" class="tb-icon-btn" style="padding:1px 4px; font-size:10px;" title="폴더 이름 변경" onclick="promptRenameFolder('${escapeHtml(f.id)}', '${escapeHtml(f.name)}')"><i class="fa-solid fa-pen"></i></button>
            <button type="button" class="tb-icon-btn" style="padding:1px 4px; font-size:10px;" title="폴더 삭제" onclick="promptDeleteFolder('${escapeHtml(f.id)}', '${escapeHtml(f.name)}')"><i class="fa-solid fa-xmark"></i></button>
          </span>
          <span style="font-size:11px; color:var(--text-muted);">${fScns.length}</span>
        </span>
      </div>
      <div style="display:${isCol ? 'none' : 'flex'}; flex-direction:column; gap:2px; margin-bottom:4px;">
        ${fScns.length > 0 ? fScns.map(renderScnRow).join('') : `<div style="padding:3px 0 3px 22px; font-size:11px; color:var(--text-muted);" onclick="openScenarioCreatorModal('', '${escapeHtml(f.id)}')">+ 시나리오 추가</div>`}
      </div>
    `;
  });

  // Uncategorized scenarios if any
  const knownFids = new Set(folders.map(f => f.id));
  const orphanScns = scns.filter(s => !s.folder_id || !knownFids.has(s.folder_id));
  if (orphanScns.length > 0) {
    html += `<div style="font-size:11px; font-weight:700; color:var(--text-muted); padding:6px 6px 2px 6px;">미분류</div>` + orphanScns.map(renderScnRow).join('');
  }
  if (folders.length === 0 && scns.length === 0) {
    html += `<div style="padding:10px 8px; font-size:11px; line-height:1.5; color:var(--text-muted);">폴더가 없습니다.<br>상단 폴더 추가 아이콘 또는 <b>+ 시나리오 생성</b>으로 시작하세요.</div>`;
  }

  const prevTreeScroll = treeEl.scrollTop;
  treeEl.innerHTML = html;
  if (prevTreeScroll > 0) treeEl.scrollTop = prevTreeScroll;
}

function toggleFolderCollapse(fid) {
  if (WS_STATE.collapsedFolders.has(fid)) WS_STATE.collapsedFolders.delete(fid);
  else WS_STATE.collapsedFolders.add(fid);
  renderScenarioFolderTree();
}

function toggleExpandCollapseAllFolders() {
  const allIds = ['__fav__', ...WS_STATE.folders.map(f => f.id)];
  if (WS_STATE.collapsedFolders.size > 0) {
    WS_STATE.collapsedFolders.clear();
  } else {
    allIds.forEach(id => WS_STATE.collapsedFolders.add(id));
  }
  renderScenarioFolderTree();
}

async function promptCreateFolder() {
  const name = await openSsqInputModal({
    title: '새 폴더',
    subtitle: '폴더 이름을 입력하세요.',
    label: '폴더 이름',
    placeholder: '폴더 이름',
    defaultValue: '',
  });
  if (!name || !name.trim()) return;
  const r = await fetch('/api/ws/folders', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name: name.trim() }),
  });
  const res = await r.json();
  if (res.status === 'success') {
    showToast(`📁 '${name.trim()}' 폴더가 생성되었습니다.`, 'success');
    loadWorkspaceBootstrap(true);
  }
}

async function promptRenameFolder(fid, oldName) {
  const name = await openSsqInputModal({
    title: '폴더 이름 변경',
    subtitle: '변경할 폴더 이름을 입력하세요.',
    label: '폴더 이름',
    placeholder: '폴더 이름',
    defaultValue: oldName || '',
  });
  if (!name || !name.trim() || name.trim() === oldName) return;
  await fetch(`/api/ws/folders/${encodeURIComponent(fid)}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name: name.trim() }),
  });
  showToast('폴더 이름이 변경되었습니다.', 'info');
  loadWorkspaceBootstrap(true);
}

async function promptDeleteFolder(fid, name) {
  if (!confirm(`'${name}' 폴더를 삭제하시겠습니까?\n(폴더 안의 시나리오는 삭제되지 않고 다른 기본 폴더로 안전하게 이동됩니다.)`)) return;
  await fetch(`/api/ws/folders/${encodeURIComponent(fid)}`, { method: 'DELETE' });
  showToast(`'${name}' 폴더가 삭제되었습니다.`, 'info');
  loadWorkspaceBootstrap(true);
}

// ==========================================================================
// 3. Scenario Dedicated Workspace vs Quick Bulk URL Mode
// ==========================================================================
function selectScenarioWorkspace(scnId) {
  const switchedScenario = WS_STATE.selectedScenarioId !== scnId;
  WS_STATE.quickUrlMode = false;
  WS_STATE.selectedScenarioId = scnId;
  if (switchedScenario) {
    WS_STATE.queueScrollTop.scn = 0;
    const prevScnQ = document.getElementById('triageQueue_scn');
    if (prevScnQ) prevScnQ.scrollTop = 0;
  }
  const scn = WS_STATE.scenarios.find(s => s.id === scnId);
  if (scn && scn.folder_id) WS_STATE.selectedFolderId = scn.folder_id;
  WS_STATE.defectScopeMode = 'scenario';
  renderScenarioFolderTree();
  renderScenarioWorkspaceView();
  syncWorkspaceDefectsCard();
}

function selectQaFolderScope(folderId) {
  WS_STATE.quickUrlMode = false;
  WS_STATE.selectedFolderId = folderId || '__all__';
  WS_STATE.defectScopeMode = 'folder';
  if (WS_STATE.collapsedFolders.has(folderId)) {
    WS_STATE.collapsedFolders.delete(folderId);
  }
  // Ensure active scenario belongs to this folder if one exists
  const scns = WS_STATE.scenarios || [];
  let folderScns = scns;
  if (folderId === '__fav__') folderScns = scns.filter(s => s.favorite);
  else if (folderId && folderId !== '__all__') folderScns = scns.filter(s => s.folder_id === folderId);
  if (folderScns.length > 0 && !folderScns.some(s => s.id === WS_STATE.selectedScenarioId)) {
    WS_STATE.selectedScenarioId = folderScns[0].id;
  }
  renderScenarioFolderTree();
  renderScenarioWorkspaceView();
  syncWorkspaceDefectsCard();
}

function setDefectScopeMode(mode) {
  const scn = getActiveScenarioObj();
  if (mode === 'folder') {
    WS_STATE.defectScopeMode = 'folder';
    if (!WS_STATE.selectedFolderId && scn) WS_STATE.selectedFolderId = scn.folder_id || '__all__';
  } else {
    WS_STATE.defectScopeMode = 'scenario';
  }
  renderScenarioFolderTree();
  syncWorkspaceDefectsCard();
}

function _bugToDefectItem(b) {
  return {
    exact_sig: b.exact_sig || b.bug_id,
    rule_sig: b.rule_sig || '',
    severity: b.severity || (b.priority === 'P0' ? 'Critical' : (b.priority === 'P1' ? 'High' : (b.priority === 'P3' ? 'Low' : 'Medium'))),
    source: b.bug_kind || 'UI QA',
    device: b.device || 'Desktop',
    page_url: b.page_url || '',
    jira_title: b.title || '검출된 결함',
    jira_full: b.jira_full || b.title || '',
    detail_kr: b.detail_kr || '',
    location_url: b.location_url || b.page_url || '',
    section_title: b.section_title || '',
    component: b.component || '',
    position_str: b.position_str || '',
    target_text: b.target_text || '',
    start_url: b.start_url || '',
    final_url: b.final_url || '',
    img_src: b.img_src || '',
    page_screenshot: b.page_screenshot || '',
    jira_stamped_key: b.jira_key || '',
    jira_stamped_url: b.jira_url || '',
    diff_status: b.rechecked_at ? 'persistent' : 'new',
  };
}

async function syncWorkspaceDefectsCard(latestRunRecord) {
  if (WS_STATE.quickUrlMode) return;
  const card = document.getElementById('defectsCard');
  const scopeBar = document.getElementById('defectsScopeBar');
  const rBtn = document.getElementById('btnOpenReport');
  const regBanner = document.getElementById('regressionDiffBanner');
  if (!card || typeof renderDefects !== 'function') return;

  const scn = getActiveScenarioObj();
  if (!scn && WS_STATE.defectScopeMode !== 'folder') {
    card.style.display = 'none';
    return;
  }

  const folderId = WS_STATE.selectedFolderId || (scn ? scn.folder_id : '__all__');
  const folderObj = (WS_STATE.folders || []).find(f => f.id === folderId);
  const folderLabel = folderId === '__all__'
    ? '전체 QA 폴더'
    : (folderId === '__fav__' ? '나의 즐겨찾기' : (folderObj ? folderObj.name : 'QA 폴더'));

  // Render Scope Toggle Pills in defectsCard Header
  if (scopeBar && scn) {
    const isScnMode = WS_STATE.defectScopeMode !== 'folder';
    scopeBar.innerHTML = `
      <div class="ws-seg-group" style="margin-left:4px;">
        <button type="button" class="ws-seg-btn ${isScnMode ? 'active' : ''}" onclick="setDefectScopeMode('scenario')" title="현재 선택한 시나리오의 검출 결함만 표시">
          <i class="fa-regular fa-file-lines"></i> 시나리오: ${escapeHtml(scn.name.slice(0, 22))}
        </button>
        <button type="button" class="ws-seg-btn ${!isScnMode ? 'active' : ''}" onclick="setDefectScopeMode('folder')" title="현재 소속된 QA 폴더 내 모든 시나리오의 결함 모아보기">
          <i class="fa-regular fa-folder-open"></i> QA 폴더: ${escapeHtml(folderLabel)}
        </button>
      </div>
    `;
  }

  let scopedDefects = [];
  let reportFile = '';
  let hasAnyRunOrBug = false;

  if (WS_STATE.defectScopeMode === 'folder') {
    const scns = WS_STATE.scenarios || [];
    let targetIds = new Set();
    if (folderId === '__all__') scns.forEach(s => targetIds.add(s.id));
    else if (folderId === '__fav__') scns.filter(s => s.favorite).forEach(s => targetIds.add(s.id));
    else scns.filter(s => s.folder_id === folderId).forEach(s => targetIds.add(s.id));

    const folderBugs = (WS_STATE.bugs || []).filter(b => targetIds.has(b.scenario_id) && b.status !== 'closed');
    scopedDefects = folderBugs.map(_bugToDefectItem);
    hasAnyRunOrBug = targetIds.size > 0 || Boolean(scn);
  } else if (scn) {
    // 1. Try loading latest run detail for this scenario if a run exists (preserve cached latestRunByScn when called without args)
    if (latestRunRecord !== undefined) {
      WS_STATE.latestRunByScn[scn.id] = latestRunRecord;
    }
    const effRunRec = (latestRunRecord !== undefined) ? latestRunRecord : (WS_STATE.latestRunByScn[scn.id] || null);
    let runId = '';
    if (effRunRec) {
      runId = effRunRec.run_id || String(effRunRec.timestamp || '').replace(/[\s:]/g, '');
      reportFile = effRunRec.report_filename || '';
      hasAnyRunOrBug = true;
    }
    if (runId) {
      let detail = WS_STATE.runDetailCache[runId];
      if (!detail) {
        try {
          const r = await fetch(`/api/ws/runs/${encodeURIComponent(runId)}`);
          const js = await r.json();
          if (js.status === 'success' && js.detail) {
            detail = js.detail;
            WS_STATE.runDetailCache[runId] = detail;
          }
        } catch (e) {}
      }
      if (detail) {
        if (detail.report_filename) reportFile = detail.report_filename;
        if (Array.isArray(detail.defects) && detail.defects.length > 0) {
          scopedDefects = detail.defects;
        }
        const cartBtnWrap = document.getElementById('wsLastRunCartBtnWrap');
        if (cartBtnWrap) {
          let cartEv = null;
          (detail.steps || []).forEach(st => {
            (st.sub_checks || []).forEach(sc => {
              if (!cartEv && sc.evidence_img) cartEv = sc;
            });
          });
          cartBtnWrap.innerHTML = cartEv
            ? `<button type="button" class="ws-btn" style="border-color:rgba(56,189,248,0.45); color:#38bdf8;" onclick="openTriageImagePreviewModal('${escapeHtml(cartEv.evidence_img)}', '${escapeHtml((cartEv.name || '') + ' · ' + (cartEv.detail || ''))}')"><i class="fa-solid fa-cart-shopping"></i> 카트 담김 화면</button>`
            : '';
        }
      }
    }
    // 2. Fallback / sync with active non-closed Kanban bugs of this scenario so excluded ('버그 아님') items don't linger and legacy runs still show their defects!
    const closedSigs = new Set(
      (WS_STATE.bugs || [])
        .filter(b => b.scenario_id === scn.id && b.status === 'closed')
        .map(b => b.exact_sig)
        .filter(Boolean)
    );
    if (scopedDefects.length > 0) {
      scopedDefects = scopedDefects.filter(d => !closedSigs.has(d.exact_sig));
    } else {
      const scnBugs = (WS_STATE.bugs || []).filter(b => b.scenario_id === scn.id && b.status !== 'closed');
      if (scnBugs.length > 0) {
        scopedDefects = scnBugs.map(_bugToDefectItem);
        hasAnyRunOrBug = true;
      }
    }
  }

  if (!hasAnyRunOrBug && scopedDefects.length === 0) {
    card.style.display = 'none';
    return;
  }

  // Update severity counters strictly from scopedDefects
  const sevCounts = { critical: 0, high: 0, medium: 0, low: 0 };
  scopedDefects.forEach(d => {
    const k = String(d.severity || 'low').toLowerCase();
    if (sevCounts[k] !== undefined) sevCounts[k]++;
  });
  document.getElementById('statCritical').innerText = sevCounts.critical;
  document.getElementById('statHigh').innerText = sevCounts.high;
  document.getElementById('statMedium').innerText = sevCounts.medium;
  document.getElementById('statLow').innerText = sevCounts.low;

  if (regBanner) regBanner.style.display = 'none';
  if (rBtn) {
    if (reportFile) {
      rBtn.href = '/reports/' + encodeURIComponent(reportFile);
      rBtn.style.display = 'inline-flex';
    } else {
      rBtn.style.display = 'none';
    }
  }

  card.style.display = 'block';
  renderDefects(scopedDefects, true);
}

async function downloadScopedExcelReport() {
  if (!WS_STATE.quickUrlMode && typeof latestDefectsCache !== 'undefined' && Array.isArray(latestDefectsCache)) {
    const scn = getActiveScenarioObj();
    const label = WS_STATE.defectScopeMode === 'folder' ? 'QA_Folder' : (scn ? scn.name : 'Scenario');
    try {
      const r = await fetch('/api/export_excel', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ defects: latestDefectsCache, scope_label: label }),
      });
      if (r.ok) {
        const blob = await r.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `Samsung_QA_${label.replace(/[^a-zA-Z0-9가-힣_-]/g, '_').slice(0, 30)}.xlsx`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        return;
      }
    } catch (e) {}
  }
  window.location.href = '/api/export_excel';
}

function switchQuickUrlMode(enableQuick) {
  WS_STATE.quickUrlMode = Boolean(enableQuick);
  if (!WS_STATE.quickUrlMode && !WS_STATE.selectedScenarioId && WS_STATE.scenarios.length > 0) {
    WS_STATE.selectedScenarioId = WS_STATE.scenarios[0].id;
  }
  renderScenarioFolderTree();
  renderScenarioWorkspaceView();
  syncWorkspaceDefectsCard();
}

function getActiveScenarioObj() {
  if (WS_STATE.quickUrlMode) return null;
  return WS_STATE.scenarios.find(s => s.id === WS_STATE.selectedScenarioId) || null;
}

function renderScenarioWorkspaceView() {
  const scnCard = document.getElementById('wsScenarioDetailWrap');
  const quickCard = document.getElementById('qaInputCard');
  const topHeaderTitle = document.getElementById('wsTopStripTitle');
  const topHeaderSub = document.getElementById('wsTopStripSub');
  const btnModeToggle = document.getElementById('btnSwitchQuickMode');

  const scn = getActiveScenarioObj();
  if (!scn || WS_STATE.quickUrlMode) {
    if (scnCard) scnCard.style.display = 'none';
    if (quickCard) quickCard.style.display = 'block';
    if (topHeaderTitle) topHeaderTitle.innerText = '빠른 대량 URL 검사';
    if (topHeaderSub) topHeaderSub.innerText = '시나리오 저장 없이 여러 URL이나 엑셀(.xlsx)·TXT 파일을 바로 붙여넣어 실행합니다';
    if (btnModeToggle && WS_STATE.scenarios.length > 0) {
      btnModeToggle.innerHTML = '<i class="fa-regular fa-file-lines"></i> 시나리오 보기로 전환';
      btnModeToggle.onclick = () => switchQuickUrlMode(false);
    }
    loadHistoryData();
    return;
  }

  if (scnCard) scnCard.style.display = 'block';
  if (quickCard) quickCard.style.display = 'none';
  if (topHeaderTitle) topHeaderTitle.innerText = '시나리오 상세';
  if (topHeaderSub) topHeaderSub.innerText = '선택한 시나리오의 실행·결과·히스토리를 확인합니다';
  if (btnModeToggle) {
    btnModeToggle.innerHTML = '<i class="fa-solid fa-bolt"></i> 빠른 대량 URL 입력';
    btnModeToggle.onclick = () => switchQuickUrlMode(true);
  }

  // Sync hidden urlInput & config so existing startQA/pollState work seamlessly
  const uInput = document.getElementById('urlInput');
  if (uInput) uInput.value = (scn.urls || []).join('\n');
  setDevice(scn.device || 'desktop');
  setHeadless(scn.headless !== false);
  setMode(scn.mode || 'auto');
  setConcurrency(scn.concurrency || 2);
  if (typeof syncQuickDeviceSwitchersUI === 'function') {
    syncQuickDeviceSwitchersUI(scn.device || 'desktop');
  }

  // Populate Scenario Hero Card
  const starEl = document.getElementById('wsScnFavStar');
  if (starEl) {
    starEl.innerHTML = scn.favorite
      ? '<i class="fa-solid fa-star" style="color:#c69026;"></i>'
      : '<i class="fa-regular fa-star" style="color:var(--text-muted);"></i>';
  }
  document.getElementById('wsScnTitle').innerText = scn.name || '-';
  document.getElementById('wsScnDesc').innerText = scn.desc || '';

  // Folder Mover Select
  const folderSel = document.getElementById('wsScnFolderSelect');
  if (folderSel) {
    folderSel.innerHTML = WS_STATE.folders.map(f =>
      `<option value="${escapeHtml(f.id)}" ${f.id === scn.folder_id ? 'selected' : ''}>${escapeHtml(f.name)}</option>`
    ).join('');
  }

  // URLs display
  const urlsWrap = document.getElementById('wsScnUrlsLine');
  const uList = scn.urls || [];
  if (urlsWrap) {
    if (uList.length === 0) {
      urlsWrap.innerHTML = '<span style="color:var(--text-muted);">등록된 URL 없음</span>';
    } else {
      const firstU = uList[0];
      const extra = uList.length > 1 ? ` <span class="scn-meta-pill" title="${escapeHtml(uList.join('\n'))}">외 ${uList.length - 1}개 URL</span>` : '';
      urlsWrap.innerHTML = `<a href="${escapeHtml(firstU)}" target="_blank" onclick="openLiveUrl('${escapeHtml(firstU)}'); return false;" style="color:#6ca0dc; text-decoration:none; font-size:12.5px;"><i class="fa-solid fa-link" style="font-size:11px; margin-right:5px;"></i>${escapeHtml(firstU)}</a>${extra}`;
    }
  }

  // Meta pills
  const envLabel = scn.device === 'mobile' ? 'Chrome Mobile 440×956' : (scn.device === 'both' ? 'Chrome PC(1920) + MO(440)' : 'Chrome 1920×1080');
  const chk = scn.checks || {};
  const isCartOnlyScn = (chk.cart_check !== false && chk.link_group === false && chk.visual_group === false);
  const enabledCnt = ['cart_check', 'anchor', 'external_download', 'cta_landing', 'video_play', 'overlap', 'broken_image', 'blank_area', 'overflow', 'duplicated', 'pfs_filter'].filter(k => chk[k] !== false).length;
  const checkMetaBadge = isCartOnlyScn
    ? `<span class="scn-meta-pill" style="color:#38bdf8; border-color:rgba(56,189,248,0.4); font-weight:700;"><i class="fa-solid fa-cart-shopping"></i> 카트 단독 검증</span>`
    : `<span class="scn-meta-pill"><i class="fa-solid fa-magnifying-glass-chart"></i> 페이지 검사 (${enabledCnt}/11 항목)</span>`;
  document.getElementById('wsScnMetaRow').innerHTML = `
    <span class="scn-meta-pill" style="font-weight:700; color:var(--text);">${wsPrioDots(scn.priority)}</span>
    ${checkMetaBadge}
    <span class="scn-meta-pill"><i class="fa-brands fa-chrome"></i> ${envLabel}</span>
    <span class="scn-meta-pill"><i class="fa-regular fa-clock"></i> ${(scn.updated_at || scn.created_at || '').slice(0, 16)}</span>
  `;

  renderScenarioLastRunAndHistory(scn);
  renderScenarioWatchedBugs(scn);
}

function renderScenarioLastRunAndHistory(scn) {
  fetch('/api/history').then(r => r.json()).then(allRecords => {
    const list = Array.isArray(allRecords) ? allRecords : [];
    const scnRuns = list.filter(r => r.scenario_id === scn.id);
    WS_STATE.latestRunByScn[scn.id] = scnRuns[0] || WS_STATE.latestRunByScn[scn.id] || null;
    const lastBox = document.getElementById('wsScnLastRunBox');

    if (lastBox) {
      if (scnRuns.length === 0) {
        lastBox.innerHTML = `
          <div class="ssq-dotted-canvas" style="width:100%; border:1px solid var(--card-border); border-radius:8px; padding:26px; text-align:center; color:var(--text-muted); font-size:12.5px;">
            실행하면 결과가 여기에 표시됩니다.
          </div>
        `;
      } else {
        const lr = scnRuns[0];
        const prev = scnRuns[1] || null;
        const totDef = (lr.summary && lr.summary.total) || 0;
        const isStopped = Boolean(lr.stopped);
        const isPass = !isStopped && totDef === 0;
        const runId = lr.run_id || (lr.timestamp || '').replace(/[\s:]/g, '');

        const badgeHtml = isStopped
          ? `<span style="color:#9ca3af; font-weight:800; font-size:14px;"><i class="fa-solid fa-circle-stop"></i> 사용자 중단</span>`
          : (isPass
              ? `<span style="color:#3fb950; font-weight:800; font-size:14px;"><i class="fa-solid fa-check"></i> 성공</span> <span style="font-size:12px; color:#3fb950;">• 무결점 통과</span>`
              : `<span style="color:#e5534b; font-weight:800; font-size:14px;"><i class="fa-solid fa-circle-exclamation"></i> 실패</span> <span style="font-size:12px; color:#e5534b;">• 결함 ${totDef}건 검출</span>`);

        let diffText = '첫 실행 기록';
        if (prev) {
          const prevPass = !prev.stopped && ((prev.summary && prev.summary.total) || 0) === 0;
          diffText = `${wsRelativeTime(prev.timestamp)} ${prevPass ? '성공' : '실패'} → 이번 ${isPass ? '성공' : (isStopped ? '중단' : '실패')}`;
        }
        const envTxt = lr.device === 'mobile' ? 'Chrome Mobile 440×956' : (lr.device === 'both' ? 'Chrome PC + Mobile' : 'Chrome 1920×1080');

        lastBox.innerHTML = `
          <div style="flex:1; min-width:0;">
            <div style="font-size:11.5px; color:var(--text-muted); margin-bottom:6px;">
              <i class="fa-solid fa-clock-rotate-left" style="margin-right:4px;"></i>마지막 실행 결과 요약 <span style="margin-left:4px;">${wsRelativeTime(lr.timestamp)}</span>
            </div>
            <div style="display:flex; align-items:center; gap:8px; margin-bottom:6px;">${badgeHtml}</div>
            <div style="font-size:11.5px; color:var(--text-muted); display:flex; align-items:center; gap:12px; flex-wrap:wrap; margin-bottom:12px;">
              <span><i class="fa-regular fa-hourglass-half"></i> ${wsFormatDuration(lr.duration_sec || 38)}</span>
              <span><i class="fa-solid fa-code-compare"></i> ${diffText}</span>
              <span><i class="fa-solid fa-desktop"></i> ${envTxt} · ${escapeHtml(lr.run_type || '수동')} 실행</span>
            </div>
            <div style="display:flex; gap:7px; flex-wrap:wrap;">
              <button type="button" class="ws-btn" onclick="openRunDetailView('${escapeHtml(runId)}')"><i class="fa-regular fa-file-lines"></i> 결과 상세·리포트</button>
              <span id="wsLastRunCartBtnWrap" style="display:inline-flex;"></span>
              <button type="button" class="ws-btn" onclick="downloadExcelReport()"><i class="fa-regular fa-file-excel"></i> 엑셀 리포트</button>
              <button type="button" class="ws-btn" onclick="registerScenarioSchedule()"><i class="fa-regular fa-calendar-check"></i> 정기 실행 등록</button>
              <button type="button" class="ws-btn" onclick="applyScenarioToOtherUrl()"><i class="fa-solid fa-code-branch"></i> 다른 URL로 적용</button>
            </div>
          </div>
          <div class="last-run-thumb" onclick="openRunDetailView('${escapeHtml(runId)}')" style="cursor:pointer;" title="클릭하여 실행 상세 보기">
            <i class="fa-solid fa-display" style="font-size:20px; opacity:0.35; margin-bottom:4px;"></i>
            <span>${(lr.urls || []).length}개 페이지</span>
            <span class="last-run-thumb-tag">실행 결과</span>
          </div>
        `;
      }
    }

    // Sync Scoped Defects Card to Selected Scenario / QA Folder
    syncWorkspaceDefectsCard(scnRuns[0] || null);

    // Render Scenario-Scoped Grass Grid & History Table
    renderScopedGrassAndTable(scnRuns, {
      mode: WS_STATE.scnGrassMode,
      gridId: 'qaExecGrassGrid',
      tbodyId: 'qaInlineHistoryBody',
      totalPillId: 'qaGrassTotalPill',
      passCntId: 'qaGrassPassCount',
      failCntId: 'qaGrassFailCount',
      rateTxtId: 'qaGrassRateText',
      rateBarId: 'qaGrassRateBar',
      totalNumId: 'qaHistoryTotalNum',
    });
  }).catch(() => {
    syncWorkspaceDefectsCard();
  });
}

function wsBugHumanInfo(b) {
  const rawTitle = String(b.title || '').trim();
  const detailKr = String(b.detail_kr || '').trim();
  const targetTxt = String(b.target_text || '').trim();
  const hay = `${rawTitle} ${detailKr} ${b.bug_kind || ''}`.toLowerCase();

  let kindIcon = 'fa-solid fa-link-slash';
  let kindLabel = b.bug_kind || '열리지 않는 링크';
  if (hay.includes('thumbnail') || hay.includes('썸네일')) {
    kindIcon = 'fa-solid fa-photo-film';
    kindLabel = '팝업·비디오 썸네일 미노출';
  } else if (hay.includes('parallax') || hay.includes('패럴랙스')) {
    kindIcon = 'fa-solid fa-film';
    kindLabel = '패럴랙스 비디오 동작 오류';
  } else if (hay.includes('video') || hay.includes('비디오') || hay.includes('동영상')) {
    kindIcon = 'fa-solid fa-circle-play';
    kindLabel = '동영상 재생·로드 오류';
  } else if (hay.includes('overlap') || hay.includes('겹침') || hay.includes('이탈') || hay.includes('가독성')) {
    kindIcon = 'fa-solid fa-layer-group';
    kindLabel = '텍스트·요소 겹침 결함';
  } else if (hay.includes('duplicat') || hay.includes('중복')) {
    kindIcon = 'fa-regular fa-copy';
    kindLabel = '콘텐츠 중복 노출';
  } else if (hay.includes('carousel') || hay.includes('캐러셀') || hay.includes('타이틀')) {
    kindIcon = 'fa-solid fa-sliders';
    kindLabel = '캐러셀 타이틀·동작 결함';
  } else if (hay.includes('image') || hay.includes('이미지') || hay.includes('해상도')) {
    kindIcon = 'fa-regular fa-image';
    kindLabel = '이미지 미노출·해상도 결함';
  } else if (hay.includes('redirect') || hay.includes('리다이렉트')) {
    kindIcon = 'fa-solid fa-link';
    kindLabel = '목적지 URL 불일치·리다이렉트';
  } else if (hay.includes('cta') || hay.includes('link') || hay.includes('링크') || hay.includes('404')) {
    kindIcon = 'fa-solid fa-link-slash';
    kindLabel = '열리지 않는 링크';
  }

  let headline = '';
  const quoted = rawTitle.match(/\('([^']{2,90})'\)/) || rawTitle.match(/'([^']{2,90})'/);
  if (targetTxt && targetTxt.length >= 2 && targetTxt !== '-' && !/^alt 없음$/i.test(targetTxt)) {
    headline = targetTxt.split('\n')[0].trim();
  } else if (quoted && quoted[1]) {
    headline = quoted[1].trim();
  } else {
    headline = rawTitle.replace(/^\[[A-Z0-9_-]+\]\[[A-Z0-9_-]+\]\s*/i, '').trim() || rawTitle || '검출된 항목';
  }

  const cleanUrl = String(b.page_url || '').replace(/^https?:\/\//i, '') || '-';
  return { headline, kindIcon, kindLabel, cleanUrl };
}

function wsBugDeviceMeta(b) {
  const rawDevices = Array.isArray(b && b.devices) ? b.devices : [];
  const joined = [rawDevices.join(','), String((b && b.device) || '')].join(' ').trim();
  const hasMo = /mobile|\bmo\b/i.test(joined);
  const hasPc = /desktop|\bpc\b/i.test(joined) || (!hasMo);
  const pcBadge = `<span class="dev-pill dev-pc" title="표준 모니터(1920×1080) 뷰포트 검출 이슈"><i class="fa-solid fa-desktop" style="font-size:9px;"></i> PC</span>`;
  const moBadge = `<span class="dev-pill dev-mo" title="모바일 뷰포트(440×956) 검출 이슈"><i class="fa-solid fa-mobile-screen" style="font-size:9.5px;"></i> MO</span>`;
  const pcDetail = `<span class="dev-pill dev-pc" style="padding:2px 8px; font-size:11px;"><i class="fa-solid fa-desktop"></i> PC 모니터 (1920×1080)</span>`;
  const moDetail = `<span class="dev-pill dev-mo" style="padding:2px 8px; font-size:11px;"><i class="fa-solid fa-mobile-screen"></i> 모바일 (440×956)</span>`;

  if (hasPc && hasMo) {
    return {
      key: 'both',
      hasPc: true,
      hasMo: true,
      short: 'PC+MO',
      full: 'PC 모니터 + 모바일',
      badgeHtml: `<span style="display:inline-flex; align-items:center; gap:4px;">${pcBadge}${moBadge}</span>`,
      detailBadgeHtml: `<span style="display:inline-flex; align-items:center; gap:5px;">${pcDetail}${moDetail}</span>`,
    };
  }
  if (hasMo) {
    return {
      key: 'mobile',
      hasPc: false,
      hasMo: true,
      short: 'MO',
      full: 'Mobile (440×956)',
      badgeHtml: moBadge,
      detailBadgeHtml: moDetail,
    };
  }
  return {
    key: 'desktop',
    hasPc: true,
    hasMo: false,
    short: 'PC',
    full: 'PC 모니터 (1920×1080)',
    badgeHtml: pcBadge,
    detailBadgeHtml: pcDetail,
  };
}

function buildSyncEtaBugCardHtml(b) {
  const info = wsBugHumanInfo(b);
  const devMeta = wsBugDeviceMeta(b);
  const st = b.status || 'backlog';
  const idDisplay = b.jira_key ? b.jira_key : b.bug_id;
  const menuOpen = WS_STATE.openBugCardMenuId === b.bug_id;
  const isUnverified = !b.rechecked_at;

  let stIconHtml = `<i class="fa-regular fa-square" style="color:#8b94a5; font-size:11px;" title="백로그 (미확인)"></i>`;
  if (st === 'open') stIconHtml = `<i class="fa-solid fa-bug" style="color:#ef4444; font-size:11.5px;" title="실제 버그 확정 (아직 있음)"></i>`;
  else if (st === 'resolved') stIconHtml = `<i class="fa-regular fa-circle-check" style="color:#3fb950; font-size:11.5px;" title="해결됨"></i>`;
  else if (st === 'closed') stIconHtml = `<i class="fa-solid fa-box-archive" style="color:#7d8594; font-size:11px;" title="종료됨 (버그 아님)"></i>`;

  return `
    <div class="scn-wcard status-${escapeHtml(st)}" draggable="true" ondragstart="onBugCardDragStart(event, '${escapeHtml(b.bug_id)}')" onclick="openBugDetailModal('${escapeHtml(b.bug_id)}')" title="${escapeHtml(b.title || '')}">
      <div style="display:flex; align-items:center; justify-content:space-between; gap:6px;">
        <div style="display:inline-flex; align-items:center; gap:6px; min-width:0;">
          ${stIconHtml}
          <span style="font-family:Consolas,monospace; font-size:11px; color:${b.jira_key ? '#60a5fa' : 'var(--text-muted)'}; font-weight:700;">${escapeHtml(idDisplay)}</span>
          ${devMeta.badgeHtml}
          <span class="scn-meta-pill" style="padding:1px 5px; font-size:10px; font-weight:700;">${escapeHtml(b.priority || 'P2')}</span>
        </div>
        <button type="button" class="kb-dots-btn" onclick="toggleBugCardMenu(event, '${escapeHtml(b.bug_id)}')" title="상태 변경 · 메뉴">
          <i class="fa-solid fa-ellipsis-vertical"></i>
        </button>
      </div>

      ${menuOpen ? `
        <div class="kb-card-menu" onclick="event.stopPropagation();">
          ${st !== 'open' ? `<button type="button" onclick="quickBugVerdict('${escapeHtml(b.bug_id)}', 'real_bug')"><i class="fa-solid fa-bug" style="color:#ef4444; width:14px;"></i> 실제 버그 확정 (아직 있음)</button>` : ''}
          ${st !== 'resolved' ? `<button type="button" onclick="quickSetBugStatus('${escapeHtml(b.bug_id)}', 'resolved')"><i class="fa-regular fa-circle-check" style="color:#3fb950; width:14px;"></i> 해결됨으로 이동</button>` : ''}
          ${st !== 'backlog' ? `<button type="button" onclick="quickSetBugStatus('${escapeHtml(b.bug_id)}', 'backlog')"><i class="fa-regular fa-square" style="color:#8b94a5; width:14px;"></i> 백로그로 되돌리기</button>` : ''}
          ${st !== 'closed' ? `<button type="button" onclick="openNotBugChoiceModal('${escapeHtml(b.bug_id)}')"><i class="fa-solid fa-ban" style="color:#94a3b8; width:14px;"></i> 버그 아님 (종료됨)</button>` : ''}
          <div style="height:1px; background:#262d3a; margin:2px 0;"></div>
          <button type="button" onclick="closeBugCardMenus(); openBugJiraDrawer('${escapeHtml(b.bug_id)}')"><i class="fa-solid fa-ticket" style="color:#60a5fa; width:14px;"></i> ${b.jira_key ? 'Jira 티켓 확인' : 'Jira 티켓 등록'}</button>
        </div>
      ` : ''}

      <div style="font-size:13px; font-weight:800; color:var(--text); line-height:1.38; display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; word-break:break-word;">
        ${escapeHtml(info.headline)}
      </div>

      <div class="scn-wcard-kind">
        <i class="${info.kindIcon}" style="font-size:10px; opacity:0.85;"></i>
        <span style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${escapeHtml(info.kindLabel)}</span>
      </div>

      <div style="font-size:11px; color:var(--text-muted); display:flex; align-items:center; gap:5px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">
        <i class="fa-solid fa-link" style="font-size:9.5px; opacity:0.65; flex-shrink:0;"></i>
        <span style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${escapeHtml(info.cleanUrl)}</span>
      </div>

      ${st === 'backlog' ? `
        <div class="kb-verdict-row" onclick="event.stopPropagation();" style="margin-top:3px;">
          <button type="button" class="kb-verdict-btn notbug" onclick="openNotBugChoiceModal('${escapeHtml(b.bug_id)}')">버그 아님</button>
          <button type="button" class="kb-verdict-btn real" onclick="quickBugVerdict('${escapeHtml(b.bug_id)}', 'real_bug')">실제 버그 확정</button>
        </div>
      ` : ''}

      ${st === 'open' ? `
        <div class="scn-recheck-box" onclick="event.stopPropagation();">
          <div style="display:flex; align-items:flex-start; justify-content:space-between; gap:6px; font-size:11px; line-height:1.4; color:var(--text-muted);">
            <span style="flex:1;">
              <span style="color:${isUnverified ? '#ef4444' : '#f59e0b'}; font-weight:900; margin-right:3px;">▪</span>${isUnverified
                ? '발견된 뒤 아직 다시 확인하지 않았습니다 — [지금 확인]을 눌러 확인하세요'
                : `${escapeHtml(wsRelativeTime(b.rechecked_at))} 재확인됨 — 아직 재현 중`}
            </span>
            <span style="color:#d97706; font-weight:700; white-space:nowrap; flex-shrink:0;"><i class="fa-regular fa-hourglass-half" style="font-size:9.5px;"></i> ${b.days_since_found || 1}일째</span>
          </div>
          <div style="display:flex; justify-content:flex-end; gap:5px;">
            <button type="button" class="scn-recheck-btn" onclick="reverifySingleBugNow('${escapeHtml(b.bug_id)}')">
              <i class="fa-solid fa-play" style="font-size:9px;"></i> 지금 확인
            </button>
          </div>
        </div>
      ` : ''}

      ${st === 'resolved' ? `
        <div style="display:flex; align-items:center; justify-content:space-between; padding-top:5px; border-top:1px solid #252c38; font-size:11px; color:#3fb950;" onclick="event.stopPropagation();">
          <span>✓ 해결 확인됨</span>
          <button type="button" class="ws-btn" style="padding:2px 7px; font-size:10.5px;" onclick="quickSetBugStatus('${escapeHtml(b.bug_id)}', 'open')">다시 열기</button>
        </div>
      ` : ''}

      ${st === 'closed' ? `
        <div style="display:flex; align-items:center; justify-content:space-between; padding-top:5px; border-top:1px solid #252c38; font-size:11px; color:var(--text-muted);" onclick="event.stopPropagation();">
          <span>버그 아님 · 제외됨</span>
          <button type="button" class="ws-btn" style="padding:2px 7px; font-size:10.5px;" onclick="quickSetBugStatus('${escapeHtml(b.bug_id)}', 'backlog')">복원</button>
        </div>
      ` : ''}
    </div>
  `;
}

function setScnBugGroupMode(mode) {
  WS_STATE.scnBugGroupMode = mode || 'status';
  const scn = getActiveScenarioObj();
  if (scn) renderScenarioWatchedBugs(scn);
}

function setScnBugQuickFilter(f) {
  WS_STATE.scnBugQuickFilter = (WS_STATE.scnBugQuickFilter === f) ? 'all' : f;
  const scn = getActiveScenarioObj();
  if (scn) renderScenarioWatchedBugs(scn);
}

function setScnDeviceFilter(dev) {
  WS_STATE.scnDeviceFilter = (WS_STATE.scnDeviceFilter === dev) ? 'all' : dev;
  WS_STATE.queueScrollTop.scn = 0;
  const scn = getActiveScenarioObj();
  if (scn) renderScenarioWatchedBugs(scn);
}

function setKanbanDeviceFilter(dev) {
  WS_STATE.kanbanDeviceFilter = dev || 'all';
  WS_STATE.queueScrollTop.global = 0;
  const wrap = document.getElementById('kbDeviceFilterSeg');
  if (wrap) {
    wrap.querySelectorAll('button[data-kdev]').forEach(btn => {
      btn.classList.toggle('active', btn.getAttribute('data-kdev') === WS_STATE.kanbanDeviceFilter);
    });
  }
  renderKanbanBoard();
}

function setScnBugSortMode(mode) {
  WS_STATE.scnBugSortMode = mode || 'recent';
  const scn = getActiveScenarioObj();
  if (scn) renderScenarioWatchedBugs(scn);
}

function toggleBugCardMenu(ev, bugId) {
  if (ev) ev.stopPropagation();
  WS_STATE.openBugCardMenuId = (WS_STATE.openBugCardMenuId === bugId) ? '' : bugId;
  const scn = getActiveScenarioObj();
  if (scn) renderScenarioWatchedBugs(scn);
  if (typeof currentActiveTabId !== 'undefined' && currentActiveTabId === 'tabKanban') renderKanbanBoard();
}

function closeBugCardMenus() {
  if (!WS_STATE.openBugCardMenuId) return;
  WS_STATE.openBugCardMenuId = '';
  const scn = getActiveScenarioObj();
  if (scn) renderScenarioWatchedBugs(scn);
  if (typeof currentActiveTabId !== 'undefined' && currentActiveTabId === 'tabKanban') renderKanbanBoard();
}

document.addEventListener('click', () => {
  if (WS_STATE.openBugCardMenuId) closeBugCardMenus();
});

function onBugCardDragStart(ev, bugId) {
  WS_STATE.draggingBugId = bugId;
  if (ev && ev.dataTransfer) {
    ev.dataTransfer.setData('text/plain', bugId);
    ev.dataTransfer.effectAllowed = 'move';
  }
}

function onBugColDragOver(ev) {
  ev.preventDefault();
  if (ev.dataTransfer) ev.dataTransfer.dropEffect = 'move';
  const col = ev.currentTarget;
  if (col && !col.classList.contains('drag-over')) col.classList.add('drag-over');
}

function onBugColDragLeave(ev) {
  const col = ev.currentTarget;
  if (col && !col.contains(ev.relatedTarget)) col.classList.remove('drag-over');
}

async function onBugColDrop(ev, targetStatus) {
  ev.preventDefault();
  const col = ev.currentTarget;
  if (col) col.classList.remove('drag-over');
  const bugId = (ev.dataTransfer && ev.dataTransfer.getData('text/plain')) || WS_STATE.draggingBugId;
  WS_STATE.draggingBugId = '';
  if (!bugId || !targetStatus) return;
  const bug = (WS_STATE.bugs || []).find(b => b.bug_id === bugId);
  if (!bug || bug.status === targetStatus) return;
  if (targetStatus === 'open' && bug.status === 'backlog') {
    await quickBugVerdict(bugId, 'real_bug');
  } else if (targetStatus === 'closed') {
    openNotBugChoiceModal(bugId);
  } else {
    await quickSetBugStatus(bugId, targetStatus);
  }
}

async function quickSetBugStatus(bugId, newStatus) {
  WS_STATE.openBugCardMenuId = '';
  if (typeof rememberNextTriageNeighbor === 'function') rememberNextTriageNeighbor(bugId);
  const r = await fetch(`/api/ws/bugs/${encodeURIComponent(bugId)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ status: newStatus }),
  });
  const res = await r.json();
  if (res.status === 'success') {
    const labelMap = { backlog: '백로그', open: '아직 있음', resolved: '해결됨', closed: '종료됨' };
    showToast(`[${labelMap[newStatus] || newStatus}] 상태로 변경되었습니다.`, 'info');
    await loadWorkspaceBootstrap(true);
    if (WS_STATE.activeBugModalId === bugId) openBugDetailModal(bugId);
  }
}

function openNotBugChoiceModal(bugId) {
  WS_STATE.openBugCardMenuId = '';
  WS_STATE.pendingNotBugId = bugId;
  let modal = document.getElementById('ssqNotBugModal');
  if (!modal) {
    modal = document.createElement('div');
    modal.id = 'ssqNotBugModal';
    modal.className = 'modal-backdrop';
    modal.style.zIndex = '10060';
    modal.onclick = (e) => { if (e.target === modal) { modal.style.display = 'none'; WS_STATE.pendingNotBugId = ''; } };
    document.body.appendChild(modal);
  }
  modal.innerHTML = `
    <div class="modal-box" style="max-width:430px; padding:20px 22px; background:#1b1f27; border:1px solid #2b313e; border-radius:12px; box-shadow:0 22px 50px rgba(0,0,0,0.68);">
      <div style="font-size:15px; font-weight:800; color:var(--text);">버그 아님 (제외됨) 처리</div>
      <div style="font-size:12px; color:var(--text-muted); line-height:1.55; margin:8px 0 16px 0;">
        이 항목을 실제 버그가 아닌 것으로 분류하여 <b>[제외·버그아님]</b> 목록으로 이동합니다.<br>
        다음 재검증에서도 동일 요소를 자동으로 제외할지 선택하세요.
      </div>
      <div style="display:flex; justify-content:flex-end; gap:7px; flex-wrap:wrap;">
        <button type="button" class="ws-btn" onclick="document.getElementById('ssqNotBugModal').style.display='none'; WS_STATE.pendingNotBugId='';">취소 <kbd class="triage-kbd">Esc</kbd></button>
        <button type="button" class="ws-btn" onclick="confirmNotBugVerdict('${escapeHtml(bugId)}', false)">이번 건만 제외 <kbd class="triage-kbd">2</kbd></button>
        <button type="button" class="ws-btn primary-blue" onclick="confirmNotBugVerdict('${escapeHtml(bugId)}', true)">오탐 무시 등록 + 제외 <kbd class="triage-kbd">Enter</kbd></button>
      </div>
    </div>
  `;
  modal.style.display = 'flex';
}

async function confirmNotBugVerdict(bugId, addIgnore) {
  const modal = document.getElementById('ssqNotBugModal');
  if (modal) modal.style.display = 'none';
  WS_STATE.pendingNotBugId = '';
  await quickBugVerdict(bugId, 'not_bug', addIgnore);
}

function runQuickUrlFromCommandBar(cartOnly = false) {
  const inp = document.getElementById('cmdQuickUrlInput');
  const raw = (inp ? inp.value : '').trim();
  if (!raw || !/^https?:\/\//i.test(raw)) {
    showToast('검사할 삼성닷컴 URL(https://...)을 입력해 주세요.', 'warning');
    if (inp) inp.focus();
    return;
  }
  switchTab('tabQA');
  switchQuickUrlMode(true);
  const uBox = document.getElementById('urlInput');
  if (uBox) uBox.value = raw;
  startQA({
    urls: [raw],
    mode: cartOnly ? 'cart_only' : undefined,
    scenario_name: cartOnly ? '커맨드바 카트 단독 검증' : '커맨드바 즉시 검증',
    run_type: '수동',
  });
}

function startCartOnlyQuickQA() {
  const urlText = (document.getElementById('urlInput')?.value || '').trim();
  if (!urlText) {
    showToast('카트 검증할 URL을 입력해 주세요.', 'warning');
    return;
  }
  const urls = urlText.split(/[\r\n,;]+/).map(u => u.trim()).filter(u => u.startsWith('http'));
  if (urls.length === 0) {
    showToast('올바른 형식(http:// 또는 https://)의 URL이 없습니다.', 'warning');
    return;
  }
  startQA({
    urls,
    mode: 'cart_only',
    scenario_name: '빠른 카트 단독 검증',
    run_type: '수동',
  });
}

function openTriageImagePreviewModal(imgUrl, caption) {
  if (!imgUrl) return;
  let m = document.getElementById('ssqImgZoomModal');
  if (!m) {
    m = document.createElement('div');
    m.id = 'ssqImgZoomModal';
    m.className = 'modal-backdrop';
    m.style.zIndex = '10080';
    m.onclick = (e) => { if (e.target === m) m.style.display = 'none'; };
    document.body.appendChild(m);
  }
  m.innerHTML = `
    <div class="modal-box" style="max-width:92vw; max-height:90vh; padding:14px 16px; background:#11151d; border:1px solid #2b3446; border-radius:12px; display:flex; flex-direction:column; gap:10px;">
      <div style="display:flex; align-items:center; justify-content:space-between; gap:12px;">
        <span style="font-size:13px; font-weight:800; color:var(--text); overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${escapeHtml(caption || '증적 캡처 확대 보기')}</span>
        <button type="button" class="ws-btn" onclick="document.getElementById('ssqImgZoomModal').style.display='none'">닫기</button>
      </div>
      <div style="overflow:auto; max-height:80vh; display:flex; justify-content:center; background:#0b0e14; border-radius:8px; padding:8px;">
        <img src="${escapeHtml(imgUrl)}" alt="Evidence" style="max-width:100%; height:auto; border-radius:6px;">
      </div>
    </div>
  `;
  m.style.display = 'flex';
}

function selectTriageInspectorBug(scope, bugId) {
  if (scope === 'scn') {
    WS_STATE.scnSelectedBugId = bugId;
  } else {
    WS_STATE.globalSelectedBugId = bugId;
  }

  const queueEl = document.getElementById('triageQueue_' + scope);
  const detailEl = document.getElementById('triageDetail_' + scope);
  const targetBug = (WS_STATE.bugs || []).find(b => b.bug_id === bugId);
  if (queueEl && detailEl && targetBug) {
    const savedTop = queueEl.scrollTop;
    WS_STATE.queueScrollTop[scope] = savedTop;
    queueEl.querySelectorAll('.triage-q-row').forEach(row => {
      row.classList.toggle('selected', row.getAttribute('data-bug-id') === bugId);
    });
    detailEl.innerHTML = buildTriageDetailPaneInnerHtml(targetBug);
    detailEl.scrollTop = 0;
    queueEl.scrollTop = savedTop;
    return;
  }

  if (scope === 'scn') {
    const scn = getActiveScenarioObj();
    if (scn) renderScenarioWatchedBugs(scn);
  } else {
    renderKanbanBoard();
  }
}

function setTriageStatusTab(scope, tabKey) {
  WS_STATE.queueScrollTop[scope] = 0;
  const prevQ = document.getElementById('triageQueue_' + scope);
  if (prevQ) prevQ.scrollTop = 0;
  if (scope === 'scn') {
    WS_STATE.scnTriageTab = tabKey;
    const scn = getActiveScenarioObj();
    if (scn) renderScenarioWatchedBugs(scn);
  } else {
    WS_STATE.globalTriageTab = tabKey;
    renderKanbanBoard();
  }
}

function setGlobalInspectorViewMode(mode) {
  WS_STATE.globalInspectorViewMode = mode === 'board' ? 'board' : 'split';
  document.getElementById('kbViewModeBtnSplit')?.classList.toggle('active', WS_STATE.globalInspectorViewMode === 'split');
  document.getElementById('kbViewModeBtnBoard')?.classList.toggle('active', WS_STATE.globalInspectorViewMode === 'board');
  const splitEl = document.getElementById('kbInspectorSplitWrap');
  const boardEl = document.getElementById('kbLaneBoardWrap');
  if (splitEl) splitEl.style.display = WS_STATE.globalInspectorViewMode === 'split' ? 'block' : 'none';
  if (boardEl) boardEl.style.display = WS_STATE.globalInspectorViewMode === 'board' ? 'grid' : 'none';
  renderKanbanBoard();
}

function copyBugJiraTextQuick(bugId) {
  const b = (WS_STATE.bugs || []).find(x => x.bug_id === bugId);
  if (!b) return;
  navigator.clipboard?.writeText(b.title || '').then(() => {
    showToast('표준 Jira 제목이 클립보드에 복사되었습니다.', 'success');
  }).catch(() => {});
}

function buildTriageDetailPaneInnerHtml(activeBug) {
  const dInfo = wsBugHumanInfo(activeBug);
  const devMeta = wsBugDeviceMeta(activeBug);
  const st = activeBug.status || 'backlog';
  const evImg = (activeBug.img_src && !String(activeBug.img_src).startsWith('HTML_')) ? activeBug.img_src : (activeBug.page_screenshot || '');
  const isRedBoxCrop = evImg && String(evImg).includes('evidence_');
  const liveHref = activeBug.location_url || activeBug.page_url || '';

  let evidenceHtml = '';
  if (evImg) {
    evidenceHtml = `
      <div class="triage-evidence-stage" onclick="openTriageImagePreviewModal('${escapeHtml(evImg)}', '${escapeHtml(dInfo.headline)}')">
        <span class="triage-evidence-tag"><i class="fa-solid fa-camera"></i> ${isRedBoxCrop ? '결함 부위 자동 캡처 (클릭하여 확대)' : '검출 대상 리소스·화면 프리뷰 (클릭하여 확대)'}</span>
        <img src="${escapeHtml(evImg)}" alt="Evidence" onerror="this.parentElement.innerHTML='<div style=\\'padding:26px;font-size:12px;color:var(--text-muted);text-align:center;\\'><i class=\\'fa-regular fa-image\\' style=\\'font-size:20px;display:block;margin-bottom:6px;opacity:0.5;\\'></i>원본 리소스 응답 없음 (404 / 엑박 상태 확인됨)</div>';">
      </div>
    `;
  } else {
    evidenceHtml = `
      <div class="triage-evidence-stage" style="padding:18px; align-items:stretch; justify-content:center; gap:10px;">
        <div style="font-size:11px; font-weight:800; color:#93c5fd; display:flex; align-items:center; gap:6px;">
          <i class="fa-solid fa-route"></i> 링크 · 네트워크 경로 진단 요약
        </div>
        <div style="background:#141923; border:1px solid #263042; border-radius:7px; padding:10px 12px; font-size:11.5px; display:flex; flex-direction:column; gap:6px;">
          <div><span style="color:var(--text-muted); margin-right:6px;">검사 페이지:</span><span style="font-family:Consolas,monospace; color:var(--text); word-break:break-all;">${escapeHtml(activeBug.page_url || '-')}</span></div>
          ${activeBug.start_url ? `<div><span style="color:var(--text-muted); margin-right:6px;">클릭 대상 URL:</span><span style="font-family:Consolas,monospace; color:#cbd5e1; word-break:break-all;">${escapeHtml(activeBug.start_url)}</span></div>` : ''}
          ${activeBug.final_url ? `<div><span style="color:var(--text-muted); margin-right:6px;">최종 도달 URL:</span><span style="font-family:Consolas,monospace; color:#fca5a5; word-break:break-all;">${escapeHtml(activeBug.final_url)}</span></div>` : ''}
        </div>
      </div>
    `;
  }

  const recheckBanner = !activeBug.rechecked_at
    ? `<span style="color:#f87171; font-weight:700;">▪ 최초 검출 후 아직 재검증 전입니다</span>`
    : `<span style="color:#fbbf24; font-weight:700;">▪ ${escapeHtml(wsRelativeTime(activeBug.rechecked_at))} 재검증됨 (누적 ${activeBug.confirm_count || 1}회 재현)</span>`;

  return `
    <!-- Top One-Click Verdict Bar -->
    <div class="triage-verdict-bar">
      <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
        <button type="button" class="triage-vbtn v-real ${st === 'open' ? 'is-current' : ''}" onclick="quickBugVerdict('${escapeHtml(activeBug.bug_id)}', 'real_bug')" title="단축키: 숫자 1">
          <i class="fa-solid fa-check-circle"></i> ${st === 'open' ? '실제 버그 확정됨' : '실제 버그 확정'} <kbd class="triage-kbd">1</kbd>
        </button>
        <button type="button" class="triage-vbtn v-notbug ${st === 'closed' ? 'is-current' : ''}" onclick="openNotBugChoiceModal('${escapeHtml(activeBug.bug_id)}')" title="단축키: 숫자 2">
          <i class="fa-solid fa-ban"></i> 버그 아님 (제외) <kbd class="triage-kbd">2</kbd>
        </button>
        <button type="button" class="triage-vbtn ${st === 'resolved' ? 'is-current' : ''}" style="border-color:rgba(52,179,104,0.45); color:#6ee7b7;" onclick="quickSetBugStatus('${escapeHtml(activeBug.bug_id)}', 'resolved')" title="단축키: 숫자 3">
          <i class="fa-regular fa-circle-check"></i> ${st === 'resolved' ? '해결 완료됨' : '해결 완료'} <kbd class="triage-kbd">3</kbd>
        </button>
      </div>
      <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
        <button type="button" class="triage-vbtn v-recheck" onclick="reverifySingleBugNow('${escapeHtml(activeBug.bug_id)}')" title="이 이슈가 검출된 ${devMeta.full} 환경으로 해당 URL만 즉시 재검증합니다">
          <i class="fa-solid fa-play" style="font-size:10px;"></i> 지금 재확인 (${devMeta.short})
        </button>
        <button type="button" class="ws-btn" onclick="openBugJiraDrawer('${escapeHtml(activeBug.bug_id)}')">
          <i class="fa-solid fa-ticket"></i> ${activeBug.jira_key ? escapeHtml(activeBug.jira_key) : 'Jira 등록'}
        </button>
        <button type="button" class="ws-btn" onclick="openBugDetailModal('${escapeHtml(activeBug.bug_id)}')" title="담당자 배정 및 코멘트 기록">
          <i class="fa-regular fa-comment-dots"></i> 상세·코멘트
        </button>
      </div>
    </div>

    <!-- High-Speed Keyboard Triage Guide Bar -->
    <div class="triage-hotkey-strip">
      <span style="color:#93c5fd; font-weight:800; display:inline-flex; align-items:center; gap:5px;"><i class="fa-regular fa-keyboard"></i>고속 판정</span>
      <span class="hk-chip"><kbd class="triage-kbd">↑</kbd><kbd class="triage-kbd">↓</kbd> 이동</span>
      <span class="hk-chip"><kbd class="triage-kbd">1</kbd> 확정</span>
      <span class="hk-chip"><kbd class="triage-kbd">2</kbd> 제외</span>
      <span class="hk-chip"><kbd class="triage-kbd">3</kbd> 해결</span>
      <span class="hk-chip"><kbd class="triage-kbd">Space</kbd> 캡처 확대</span>
      <span class="hk-chip"><kbd class="triage-kbd">O</kbd> 라이브 열기</span>
    </div>

    <!-- Headline & Category Summary -->
    <div style="display:flex; align-items:flex-start; justify-content:space-between; gap:10px; flex-wrap:wrap;">
      <div style="min-width:0; flex:1;">
        <div style="display:flex; align-items:center; gap:7px; margin-bottom:4px; flex-wrap:wrap;">
          ${devMeta.detailBadgeHtml}
          <span class="scn-wcard-kind"><i class="${dInfo.kindIcon}"></i> ${escapeHtml(dInfo.kindLabel)}</span>
          ${activeBug.section_title ? `<span class="scn-meta-pill">섹션: ${escapeHtml(activeBug.section_title)}</span>` : ''}
          ${activeBug.position_str ? `<span class="scn-meta-pill">${escapeHtml(activeBug.position_str)}</span>` : ''}
        </div>
        <div style="font-size:15px; font-weight:900; color:var(--text); line-height:1.35; word-break:break-word;">
          ${escapeHtml(dInfo.headline)}
        </div>
      </div>
      ${liveHref ? `
        <a href="${escapeHtml(liveHref)}" target="_blank" class="ws-btn" style="padding:5px 10px; font-size:11.5px;" title="단축키: O">
          <i class="fa-solid fa-arrow-up-right-from-square"></i> 라이브 위치 열기 <kbd class="triage-kbd">O</kbd>
        </a>
      ` : ''}
    </div>

    <!-- Visual Evidence / Capture Stage -->
    ${evidenceHtml}

    <!-- Korean Reason & Jira Standard Title -->
    <div style="background:#12161f; border:1px solid #242c3b; border-radius:8px; padding:10px 12px; display:flex; flex-direction:column; gap:7px; font-size:12px;">
      <div style="color:#e2e8f0; line-height:1.5;">
        <strong style="color:#93c5fd; margin-right:6px;">검출 사유:</strong>${escapeHtml(String(activeBug.detail_kr || '-').replace(/<[^>]+>/g, ' '))}
      </div>
      <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; padding-top:6px; border-top:1px solid #1f2634;">
        <span style="font-family:Consolas,monospace; font-size:11.5px; color:var(--text-muted); overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">
          ${escapeHtml(activeBug.title || '')}
        </span>
        <button type="button" class="ws-btn" style="padding:2px 8px; font-size:10.5px;" onclick="copyBugJiraTextQuick('${escapeHtml(activeBug.bug_id)}')">
          <i class="fa-regular fa-copy"></i> 제목 복사
        </button>
      </div>
      <div style="display:flex; align-items:center; justify-content:space-between; font-size:11px; color:var(--text-muted);">
        ${recheckBanner}
        <span>담당: ${escapeHtml(activeBug.assignee || '미지정')} · 경과 ${activeBug.days_since_found || 1}일째</span>
      </div>
    </div>
  `;
}

function buildTriageTabsAndSplitHtml(scope, baseBugs, statusTab, selectedId) {
  const counts = {
    backlog: baseBugs.filter(b => (b.status || 'backlog') === 'backlog').length,
    open: baseBugs.filter(b => b.status === 'open').length,
    resolved: baseBugs.filter(b => b.status === 'resolved').length,
    closed: baseBugs.filter(b => b.status === 'closed').length,
  };
  counts.activeAll = counts.backlog + counts.open + counts.resolved;

  const tabsHtml = `
    <div class="triage-seg-tabs">
      <button type="button" class="triage-seg-btn ${statusTab === 'all' ? 'active' : ''}" onclick="setTriageStatusTab('${scope}', 'all')">
        <span>활성 전체</span><span class="triage-cnt-pill">${counts.activeAll}</span>
      </button>
      <button type="button" class="triage-seg-btn seg-backlog ${statusTab === 'backlog' ? 'active' : ''}" onclick="setTriageStatusTab('${scope}', 'backlog')">
        <i class="fa-regular fa-compass"></i><span>미확인 검토</span><span class="triage-cnt-pill">${counts.backlog}</span>
      </button>
      <button type="button" class="triage-seg-btn seg-open ${statusTab === 'open' ? 'active' : ''}" onclick="setTriageStatusTab('${scope}', 'open')">
        <i class="fa-solid fa-circle-exclamation" style="color:#ef4444;"></i><span>실제 버그 확정</span><span class="triage-cnt-pill">${counts.open}</span>
      </button>
      <button type="button" class="triage-seg-btn ${statusTab === 'resolved' ? 'active' : ''}" onclick="setTriageStatusTab('${scope}', 'resolved')">
        <i class="fa-regular fa-circle-check" style="color:#34b368;"></i><span>해결됨</span><span class="triage-cnt-pill">${counts.resolved}</span>
      </button>
      <button type="button" class="triage-seg-btn ${statusTab === 'closed' ? 'active' : ''}" onclick="setTriageStatusTab('${scope}', 'closed')">
        <i class="fa-solid fa-ban" style="color:#64748b;"></i><span>제외·버그아님</span><span class="triage-cnt-pill">${counts.closed}</span>
      </button>
    </div>
  `;

  const visibleBugs = baseBugs.filter(b => {
    const st = b.status || 'backlog';
    if (statusTab === 'all') return st !== 'closed';
    return st === statusTab;
  });

  if (visibleBugs.length === 0) {
    const emptyMsg = statusTab === 'backlog'
      ? '검토 대기 중인 신규 항목이 없습니다.'
      : (statusTab === 'open' ? '현재 확정된 미해결 실제 버그가 없습니다.' : '해당 조건에 표시할 검출 항목이 없습니다.');
    return {
      tabsHtml,
      splitHtml: `
        <div style="background:#141821; border:1px dashed #2a3344; border-radius:10px; padding:38px 18px; text-align:center; color:var(--text-muted); font-size:12.5px;">
          <i class="fa-regular fa-circle-check" style="font-size:20px; opacity:0.6; display:block; margin-bottom:8px;"></i>
          ${emptyMsg}
        </div>
      `,
      resolvedSelectedId: '',
    };
  }

  const fallbackId = (WS_STATE.nextFallbackBugId && WS_STATE.nextFallbackBugId[scope]) || '';
  let activeBug = visibleBugs.find(b => b.bug_id === selectedId)
    || (fallbackId ? visibleBugs.find(b => b.bug_id === fallbackId) : null)
    || visibleBugs[0];
  if (WS_STATE.nextFallbackBugId) WS_STATE.nextFallbackBugId[scope] = '';
  const resolvedSelectedId = activeBug.bug_id;

  const queueRowsHtml = visibleBugs.map(b => {
    const info = wsBugHumanInfo(b);
    const devMeta = wsBugDeviceMeta(b);
    const st = b.status || 'backlog';
    const isSel = b.bug_id === activeBug.bug_id;
    let stBadge = `<span style="color:#f59e0b; font-size:10.5px; font-weight:800;">● 미확인</span>`;
    if (st === 'open') stBadge = `<span style="color:#ef4444; font-size:10.5px; font-weight:800;">● 실제 버그</span>`;
    else if (st === 'resolved') stBadge = `<span style="color:#34b368; font-size:10.5px; font-weight:800;">● 해결됨</span>`;
    else if (st === 'closed') stBadge = `<span style="color:#64748b; font-size:10.5px; font-weight:800;">● 제외됨</span>`;

    return `
      <div class="triage-q-row ${isSel ? 'selected' : ''}" data-bug-id="${escapeHtml(b.bug_id)}" onclick="selectTriageInspectorBug('${scope}', '${escapeHtml(b.bug_id)}')">
        <div style="display:flex; align-items:center; justify-content:space-between; gap:6px;">
          <div style="display:inline-flex; align-items:center; gap:6px;">
            ${stBadge}
            <span style="font-family:Consolas,monospace; font-size:10.5px; color:var(--text-muted);">${escapeHtml(b.jira_key || b.bug_id)}</span>
          </div>
          <div style="display:inline-flex; align-items:center; gap:5px;">
            ${devMeta.badgeHtml}
            <span class="scn-meta-pill" style="padding:0px 5px; font-size:10px; font-weight:800;">${escapeHtml(b.priority || 'P2')}</span>
            <span style="font-size:10.5px; color:var(--text-muted);">${b.days_since_found || 1}일째</span>
          </div>
        </div>
        <div style="font-size:12.5px; font-weight:800; color:var(--text); line-height:1.35; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">
          ${escapeHtml(info.headline)}
        </div>
        <div style="display:flex; align-items:center; justify-content:space-between; gap:6px; font-size:11px; color:var(--text-muted);">
          <span style="display:inline-flex; align-items:center; gap:4px; color:#93c5fd;"><i class="${info.kindIcon}" style="font-size:10px;"></i>${escapeHtml(info.kindLabel)}</span>
          <span style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap; max-width:140px;">${escapeHtml(info.cleanUrl.replace(/^www\.samsung\.com/i, ''))}</span>
        </div>
      </div>
    `;
  }).join('');

  const splitHtml = `
    <div class="triage-split-shell">
      <div class="triage-queue-pane" id="triageQueue_${scope}" onscroll="WS_STATE.queueScrollTop['${scope}']=this.scrollTop">${queueRowsHtml}</div>
      <div class="triage-detail-pane" id="triageDetail_${scope}">${buildTriageDetailPaneInnerHtml(activeBug)}</div>
    </div>
  `;

  return { tabsHtml, splitHtml, resolvedSelectedId };
}

function renderScenarioWatchedBugs(scn) {
  const allScnBugs = (WS_STATE.bugs || []).filter(b => b.scenario_id === scn.id);
  const cntBadge = document.getElementById('wsScnWatchedBugTitle');
  const pillsWrap = document.getElementById('wsScnWatchedBugPills');
  const tabsMount = document.getElementById('wsScnTriageStatusTabs');
  const filterWrap = document.getElementById('wsScnBugFilterBar');
  const listWrap = document.getElementById('wsScnWatchedBugList');
  if (!cntBadge || !listWrap) return;

  const prevQueueEl = document.getElementById('triageQueue_scn');
  const savedQueueScroll = prevQueueEl ? prevQueueEl.scrollTop : (WS_STATE.queueScrollTop.scn || 0);

  const backlogCnt = allScnBugs.filter(b => b.status === 'backlog').length;
  const openCnt = allScnBugs.filter(b => b.status === 'open').length;
  const resCnt = allScnBugs.filter(b => b.status === 'resolved').length;
  const closedCnt = allScnBugs.filter(b => b.status === 'closed').length;
  const activeWatchedCnt = openCnt + backlogCnt;

  cntBadge.innerText = `검출 이슈 판정 인스펙터 (${activeWatchedCnt}건)`;
  if (pillsWrap) {
    const pills = [];
    if (openCnt > 0) pills.push(`<span class="exec-stat-pill" style="border-color:rgba(239,68,68,0.38); color:#fca5a5;"><span style="color:#ef4444;">●</span> 실제 버그 ${openCnt}</span>`);
    if (backlogCnt > 0) pills.push(`<span class="exec-stat-pill" style="border-color:rgba(245,158,11,0.35); color:#fde68a;"><span style="color:#f59e0b;">●</span> 미확인 ${backlogCnt}</span>`);
    if (resCnt > 0) pills.push(`<span class="exec-stat-pill"><span style="color:#34b368;">●</span> 해결 ${resCnt}</span>`);
    if (activeWatchedCnt === 0 && closedCnt > 0) pills.push(`<span class="exec-stat-pill"><span style="color:#64748b;">●</span> 제외됨 ${closedCnt}</span>`);
    pillsWrap.innerHTML = pills.join(' ');
  }

  const myName = (((typeof currentAuth !== 'undefined' ? currentAuth.profile : null) || {}).name || '').trim();
  const activeBugsForCounts = allScnBugs.filter(b => b.status !== 'closed');
  const pcCnt = activeBugsForCounts.filter(b => wsBugDeviceMeta(b).hasPc).length;
  const moCnt = activeBugsForCounts.filter(b => wsBugDeviceMeta(b).hasMo).length;
  const unassignedCnt = activeBugsForCounts.filter(b => !b.assignee).length;
  const unverifiedCnt = activeBugsForCounts.filter(b => !b.rechecked_at).length;
  const p0p1Cnt = activeBugsForCounts.filter(b => b.priority === 'P0' || b.priority === 'P1').length;

  if (filterWrap) {
    const qf = WS_STATE.scnBugQuickFilter || 'all';
    const df = WS_STATE.scnDeviceFilter || 'all';
    filterWrap.innerHTML = `
      <button type="button" class="scn-bug-fchip ${df === 'desktop' ? 'active' : ''}" onclick="setScnDeviceFilter('desktop')" title="PC 데스크톱 검출 이슈만 필터"><i class="fa-solid fa-desktop" style="font-size:9.5px; color:#93c5fd;"></i> PC ${pcCnt}</button>
      <button type="button" class="scn-bug-fchip ${df === 'mobile' ? 'active' : ''}" onclick="setScnDeviceFilter('mobile')" title="모바일 뷰포트 검출 이슈만 필터"><i class="fa-solid fa-mobile-screen" style="font-size:9.5px; color:#d8b4fe;"></i> MO ${moCnt}</button>
      <button type="button" class="scn-bug-fchip ${qf === 'unassigned' ? 'active' : ''}" onclick="setScnBugQuickFilter('unassigned')">미배정 ${unassignedCnt}</button>
      <button type="button" class="scn-bug-fchip ${qf === 'unverified' ? 'active' : ''}" onclick="setScnBugQuickFilter('unverified')">재확인 전 ${unverifiedCnt}</button>
      <button type="button" class="scn-bug-fchip ${qf === 'p0p1' ? 'active' : ''}" onclick="setScnBugQuickFilter('p0p1')">! P0-P1 ${p0p1Cnt}</button>
    `;
  }

  const todayStr = new Date().toISOString().slice(0, 10);
  let filtered = allScnBugs.filter(b => {
    const df = WS_STATE.scnDeviceFilter || 'all';
    if (df === 'desktop' && !wsBugDeviceMeta(b).hasPc) return false;
    if (df === 'mobile' && !wsBugDeviceMeta(b).hasMo) return false;
    const qf = WS_STATE.scnBugQuickFilter || 'all';
    if (qf === 'mine' && (!myName || b.assignee !== myName)) return false;
    if (qf === 'unassigned' && b.assignee) return false;
    if (qf === 'overdue' && (!b.due_date || b.due_date >= todayStr)) return false;
    if (qf === 'unverified' && b.rechecked_at) return false;
    if (qf === 'p0p1' && b.priority !== 'P0' && b.priority !== 'P1') return false;
    return true;
  });

  const prioRank = { P0: 0, P1: 1, P2: 2, P3: 3, P4: 4 };
  const sortMode = WS_STATE.scnBugSortMode || 'recent';
  filtered = filtered.slice().sort((a, b) => {
    if (sortMode === 'priority') return (prioRank[a.priority] ?? 2) - (prioRank[b.priority] ?? 2);
    if (sortMode === 'unverified') return (a.rechecked_at ? 1 : 0) - (b.rechecked_at ? 1 : 0);
    if (sortMode === 'oldest') return String(a.created_at || '').localeCompare(String(b.created_at || ''));
    return String(b.created_at || '').localeCompare(String(a.created_at || ''));
  });

  const built = buildTriageTabsAndSplitHtml('scn', filtered, WS_STATE.scnTriageTab || 'all', WS_STATE.scnSelectedBugId);
  WS_STATE.scnSelectedBugId = built.resolvedSelectedId;
  if (tabsMount) tabsMount.innerHTML = built.tabsHtml;
  listWrap.innerHTML = built.splitHtml;
  const nextQueueEl = document.getElementById('triageQueue_scn');
  if (nextQueueEl && savedQueueScroll > 0) {
    nextQueueEl.scrollTop = savedQueueScroll;
    WS_STATE.queueScrollTop.scn = nextQueueEl.scrollTop;
  }
}

function toggleScnWatchedBugsDrawer() {
  const body = document.getElementById('wsScnWatchedBugBody');
  const chev = document.getElementById('wsScnWatchedBugChev');
  if (!body) return;
  const open = body.style.display === 'none';
  body.style.display = open ? 'flex' : 'none';
  if (chev) chev.className = open ? 'fa-solid fa-chevron-up' : 'fa-solid fa-chevron-down';
}

async function toggleActiveScenarioFavorite() {
  const scn = getActiveScenarioObj();
  if (!scn) return;
  await fetch(`/api/ws/scenarios/${encodeURIComponent(scn.id)}/favorite`, { method: 'POST' });
  loadWorkspaceBootstrap(true);
}

async function changeActiveScenarioFolder(newFolderId) {
  const scn = getActiveScenarioObj();
  if (!scn) return;
  await fetch(`/api/ws/scenarios/${encodeURIComponent(scn.id)}/move`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ folder_id: newFolderId }),
  });
  showToast('시나리오 폴더 위치가 변경되었습니다.', 'success');
  loadWorkspaceBootstrap(true);
}

async function deleteActiveScenario() {
  const scn = getActiveScenarioObj();
  if (!scn) return;
  if (!confirm(`'${scn.name}' 시나리오를 삭제하시겠습니까?`)) return;
  await fetch(`/api/ws/scenarios/${encodeURIComponent(scn.id)}`, { method: 'DELETE' });
  showToast('시나리오가 삭제되었습니다.', 'info');
  WS_STATE.selectedScenarioId = '';
  loadWorkspaceBootstrap(false);
}

function runActiveScenarioNow() {
  const scn = getActiveScenarioObj();
  if (!scn) return;
  if (!scn.urls || scn.urls.length === 0) {
    showToast('시나리오에 검사할 URL이 없습니다. [설정 수정]에서 URL을 추가해 주세요.', 'warning');
    openScenarioCreatorModal(scn.id);
    return;
  }
  WS_STATE.quickUrlMode = false;
  WS_STATE.selectedScenarioId = scn.id;
  WS_STATE.defectScopeMode = 'scenario';
  if (scn.folder_id) WS_STATE.selectedFolderId = scn.folder_id;
  renderScenarioFolderTree();
  startQA({
    urls: scn.urls,
    scenario_id: scn.id,
    scenario_name: scn.name,
    checks: scn.checks,
    run_type: '수동',
  });
}

function runActiveScenarioCartOnly() {
  const scn = getActiveScenarioObj();
  if (!scn) return;
  if (!scn.urls || scn.urls.length === 0) {
    showToast('시나리오에 검사할 URL이 없습니다. [설정 수정]에서 URL을 추가해 주세요.', 'warning');
    openScenarioCreatorModal(scn.id);
    return;
  }
  WS_STATE.quickUrlMode = false;
  WS_STATE.selectedScenarioId = scn.id;
  WS_STATE.defectScopeMode = 'scenario';
  if (scn.folder_id) WS_STATE.selectedFolderId = scn.folder_id;
  renderScenarioFolderTree();
  showToast('🛒 링크·이미지 검사를 생략하고 [장바구니 담기 · 카트 가격]만 단독 검증합니다.', 'info');
  startQA({
    urls: scn.urls,
    mode: 'cart_only',
    scenario_id: scn.id,
    scenario_name: scn.name,
    checks: { cart_check: true, link_group: false, visual_group: false },
    run_type: '수동',
  });
}

function registerScenarioSchedule() {
  const scn = getActiveScenarioObj();
  if (!scn) return;
  openSchedulerSection();
  setTimeout(() => {
    const nEl = document.getElementById('schName');
    const uEl = document.getElementById('schUrls');
    if (nEl) nEl.value = `[정기] ${scn.name}`;
    if (uEl) uEl.value = (scn.urls || []).join('\n');
    showToast(`'${scn.name}' 시나리오 정보가 스케줄러에 자동 입력되었습니다.`, 'info');
  }, 200);
}

async function applyScenarioToOtherUrl() {
  const scn = getActiveScenarioObj();
  if (!scn) return;
  const newUrl = await openSsqInputModal({
    title: '다른 URL로 적용',
    subtitle: `'${scn.name}'의 검사 항목·환경 설정을 그대로 적용할 URL을 입력하세요.`,
    label: '검사 대상 URL',
    placeholder: 'https://www.samsung.com/...',
    defaultValue: (scn.urls || [])[0] || 'https://www.samsung.com/',
    confirmText: '검사 시작',
  });
  if (!newUrl || !newUrl.trim().startsWith('http')) return;
  startQA({
    urls: [newUrl.trim()],
    scenario_id: scn.id,
    scenario_name: scn.name,
    checks: scn.checks,
    run_type: '수동',
  });
}

// ==========================================================================
// 4. Scenario Creation / Edit Modal (Video 2 Exact Workflow)
// ==========================================================================
function openScenarioCreatorModal(editScenarioId = '', defaultFolderId = '') {
  const modal = document.getElementById('wsScenarioCreatorModal');
  if (!modal) return;

  const folderSel = document.getElementById('scnModalFolder');
  if (folderSel) {
    folderSel.innerHTML = WS_STATE.folders.length > 0
      ? WS_STATE.folders.map(f => `<option value="${escapeHtml(f.id)}">${escapeHtml(f.name)}</option>`).join('')
      : `<option value="">미분류 (새 폴더 추가 가능)</option>`;
  }

  const editing = editScenarioId ? WS_STATE.scenarios.find(s => s.id === editScenarioId) : null;
  document.getElementById('scnModalEditId').value = editing ? editing.id : '';
  document.getElementById('scnModalHeaderTitle').innerText = editing ? '시나리오 설정 수정' : '시나리오 생성';

  if (editing) {
    document.getElementById('scnModalUrls').value = (editing.urls || []).join('\n');
    if (folderSel && editing.folder_id) folderSel.value = editing.folder_id;
    document.getElementById('scnModalName').value = editing.name || '';
    document.getElementById('scnModalDesc').value = editing.desc || '';
    setScnModalPriority(editing.priority || 'Medium');
    setScnModalDevice(editing.device || 'desktop');
    setScnModalHeadless(editing.headless !== false);
    setScnModalConc(editing.concurrency || 2);
    applyChecksToModal(editing.checks || {});
  } else {
    const prefillUrls = WS_STATE.quickUrlMode ? (document.getElementById('urlInput').value || '').trim() : '';
    document.getElementById('scnModalUrls').value = prefillUrls;
    if (folderSel && defaultFolderId) folderSel.value = defaultFolderId;
    else if (folderSel && getActiveScenarioObj()) folderSel.value = getActiveScenarioObj().folder_id;
    document.getElementById('scnModalName').value = '';
    document.getElementById('scnModalDesc').value = '';
    setScnModalPriority('Medium');
    setScnModalDevice('desktop');
    setScnModalHeadless(true);
    setScnModalConc(2);
    applyChecksToModal({});
  }

  modal.style.display = 'flex';
}

function closeScenarioCreatorModal() {
  const modal = document.getElementById('wsScenarioCreatorModal');
  if (modal) modal.style.display = 'none';
}

const PAGE_TYPE_RULES_SUMMARY = {
  AUTO: '접속한 URL의 페이지 타입(PD · MKTPD · PF · PCD · PFS · Offer · Explore)을 엔진이 자동 인식하여 공통 검사 + 해당 페이지 전용 컴포넌트 룰셋을 함께 실행합니다.',
  PD: '• Price/CTA (PC 상단 Floating / MO 상·하단 분리 & Cart 가격 일치)\n• Anchor (Features·Specs·Review·Support 이동)\n• Option (Color/Capacity 변경) · Gallery 팝업 미디어 · Dimension(노출 시)\n• Highlights (아이콘 & Top4 전체 비활성 패스 / 부분 미작동 에러)\n• Features (동일 영역 중복 · 심한 오버랩 · 박스 밖 텍스트 이탈 + 자동 캡처 · all PF 리다이렉트 정상 예외)\n• User manual PDF 로드 · 하위 지원 섹션 CTA · BreadCrumb 순차 클릭 후 뒤로가기 복귀',
  MKTPD: '• 상단 네비바 노출 (PC 드롭다운/앵커 · MO 스와이프/스크롤)\n• 캐러셀 스와이프 & 하단 Swiper 바 N번째 클릭 매칭\n• 비디오 재생·일시정지·음소거 컨트롤 · 3D Viewer 색상칩/각도 반응\n• 스크롤 모션 애니메이션 · 1/3 지점 Floating CTA 팝업 · (MO) 본문 See more 펼침 · Cart 가격 일치',
  PF: '• PF 범위 규칙: 스마트폰=전체 카드 / 스마트폰 외(TV·가전 등)=상단 3줄 카드 검증\n• Filter list 옵션별 적합 제품 노출 & 링크된 PF 필터 적용 상태\n• Option (Color/Capacity) · Quick View 좌/우 팝업 · Sort 정렬 순서\n• Compare 2개 이상 체크 팝업 검증 (체크박스 미노출 시 Optional 패스) · Cart 가격 일치',
  PCD: '• Price/CTA Cart 가격 일치 · Carousel Title 전체 통일 여부\n• Option (Color/Capacity) · Search 여백/드롭다운 잘림/결과 일치 · Compare 최신 제품 변경 반영',
  PFS: '• 하위링크·디자인 공통 검사 · 전체 Carousel 메뉴 Title 유무 통일성 확인',
  Offer: '• 사전 제외: URL 내 terms/redeem 약관 페이지 및 당일 기준 프로모션 기간 만료 페이지 자동 스킵\n• Price/CTA & Bundle 총액 대비 Cart 금액 초과 여부/전 상품 담김 확인\n• Carousel Title 통일성 · Shop Product category Primary 탭 내 필터 검증',
  Explore: '• Navigation 드롭다운 하위 링크 & ↗ 표기 CTA 새 탭(target="_blank") 연결 강제 확인\n• Carousel Title 통일성 · Search 검색어/키워드 결과 연결 · Sort 드롭다운 순서 변경',
};

function previewPageTypeRuleset(pt) {
  ['AUTO', 'PD', 'MKTPD', 'PF', 'PCD', 'PFS', 'Offer', 'Explore'].forEach(k => {
    document.getElementById('ptRuleBtn_' + k)?.classList.toggle('active', k === pt);
  });
  const box = document.getElementById('ptRulesetPreviewBox');
  if (box) {
    box.style.whiteSpace = 'pre-line';
    box.innerText = PAGE_TYPE_RULES_SUMMARY[pt] || PAGE_TYPE_RULES_SUMMARY.AUTO;
  }
}

function setScnModalPriority(p) {
  const norm = wsNormalizeScnPriority(p);
  WS_STATE.editingScnPriority = norm;
  ['Low', 'Medium', 'High', 'Critical'].forEach(k => {
    const el = document.getElementById('scnPrio_' + k);
    if (el) el.classList.toggle('active', k === norm);
  });
}

function setScnModalDevice(dev) {
  WS_STATE.editingScnDevice = dev;
  ['desktop', 'mobile', 'both'].forEach(k => {
    const el = document.getElementById('scnDev_' + k);
    if (el) el.classList.toggle('active', k === dev);
  });
}

function setScnModalHeadless(h) {
  WS_STATE.editingScnHeadless = Boolean(h);
  const b1 = document.getElementById('scnHeadlessTrue');
  const b2 = document.getElementById('scnHeadlessFalse');
  if (b1) b1.classList.toggle('active', Boolean(h));
  if (b2) b2.classList.toggle('active', !h);
}

function setScnModalConc(c) {
  WS_STATE.editingScnConc = c;
  [1, 2, 3, 4].forEach(n => {
    const el = document.getElementById('scnConc_' + n);
    if (el) el.classList.toggle('active', n === c);
  });
}

function applyChecksToModal(checks) {
  const keys = ['cart_check', 'link_group', 'anchor', 'external_download', 'cta_landing', 'video_play', 'visual_group', 'overlap', 'broken_image', 'blank_area', 'overflow', 'duplicated', 'pfs_filter'];
  keys.forEach(k => {
    const el = document.getElementById('chkScn_' + k);
    if (el) el.checked = (checks[k] !== false);
  });
  toggleScnGroupChildren('link_group');
  toggleScnGroupChildren('visual_group');
}

function applyCartOnlyPresetInModal() {
  applyChecksToModal({
    cart_check: true,
    link_group: false,
    anchor: false,
    external_download: false,
    cta_landing: false,
    video_play: false,
    visual_group: false,
    overlap: false,
    broken_image: false,
    blank_area: false,
    overflow: false,
    duplicated: false,
    pfs_filter: false,
  });
  showToast('🛒 [카트 단독 프리셋]이 적용되었습니다. 장바구니 담기 및 카트 가격만 빠르게 검사합니다.', 'info');
}

function applyAllChecksPresetInModal() {
  applyChecksToModal({});
  showToast('모든 검사 항목이 활성화되었습니다.', 'info');
}

function toggleScnGroupChildren(groupKey) {
  const master = document.getElementById('chkScn_' + groupKey);
  const wrap = document.getElementById('wrapScn_' + groupKey);
  if (master && wrap) {
    wrap.style.opacity = master.checked ? '1' : '0.4';
    wrap.style.pointerEvents = master.checked ? 'auto' : 'none';
  }
}

function collectChecksFromModal() {
  const keys = ['cart_check', 'link_group', 'anchor', 'external_download', 'cta_landing', 'video_play', 'visual_group', 'overlap', 'broken_image', 'blank_area', 'overflow', 'duplicated', 'pfs_filter'];
  const out = {};
  keys.forEach(k => {
    const el = document.getElementById('chkScn_' + k);
    out[k] = el ? Boolean(el.checked) : true;
  });
  return out;
}

function handleScnModalExcelUpload(file) {
  if (!file) return;
  const fd = new FormData();
  fd.append('file', file);
  fetch('/api/upload_file', { method: 'POST', body: fd })
    .then(r => r.json())
    .then(res => {
      if (res.urls && res.urls.length > 0) {
        const cur = (document.getElementById('scnModalUrls').value || '').trim();
        document.getElementById('scnModalUrls').value = (cur ? cur + '\n' : '') + res.urls.join('\n');
        showToast(`📊 파일에서 URL ${res.urls.length}개를 추가했습니다.`, 'success');
      } else {
        showToast('파일에서 유효한 URL을 찾지 못했습니다.', 'warning');
      }
    });
}

async function promptNewFolderInsideModal() {
  const name = await openSsqInputModal({
    title: '새 폴더',
    subtitle: '시나리오를 보관할 새 폴더 이름을 입력하세요.',
    label: '폴더 이름',
    placeholder: '폴더 이름',
    defaultValue: '',
  });
  if (!name || !name.trim()) return;
  const r = await fetch('/api/ws/folders', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name: name.trim() }),
  });
  const res = await r.json();
  if (res.status === 'success' && res.folder) {
    await loadWorkspaceBootstrap(true);
    const folderSel = document.getElementById('scnModalFolder');
    if (folderSel) {
      folderSel.innerHTML = WS_STATE.folders.map(f => `<option value="${escapeHtml(f.id)}">${escapeHtml(f.name)}</option>`).join('');
      folderSel.value = res.folder.id;
    }
  }
}

async function submitScenarioModal(runImmediately = false) {
  const rawUrls = (document.getElementById('scnModalUrls').value || '').trim();
  const urls = rawUrls.split(/[\r\n,;]+/).map(u => u.trim()).filter(u => u.startsWith('http'));
  if (urls.length === 0) {
    showToast('검사할 유효한 URL(https://...)을 1개 이상 입력해 주세요.', 'warning');
    return;
  }

  const payload = {
    id: document.getElementById('scnModalEditId').value || '',
    folder_id: document.getElementById('scnModalFolder').value || '',
    name: document.getElementById('scnModalName').value.trim(),
    desc: document.getElementById('scnModalDesc').value.trim(),
    priority: WS_STATE.editingScnPriority,
    device: WS_STATE.editingScnDevice,
    headless: WS_STATE.editingScnHeadless,
    concurrency: WS_STATE.editingScnConc,
    checks: collectChecksFromModal(),
    urls: urls,
  };

  const r = await fetch('/api/ws/scenarios', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const res = await r.json();
  if (res.status === 'success' && res.scenario) {
    closeScenarioCreatorModal();
    WS_STATE.quickUrlMode = false;
    WS_STATE.selectedScenarioId = res.scenario.id;
    await loadWorkspaceBootstrap(true);
    showToast(`✅ '${res.scenario.name}' 시나리오가 저장되었습니다.`, 'success');
    if (runImmediately) {
      switchTab('tabQA');
      startQA({
        urls: res.scenario.urls,
        scenario_id: res.scenario.id,
        scenario_name: res.scenario.name,
        checks: res.scenario.checks,
        run_type: '수동',
      });
    }
  }
}

// ==========================================================================
// 5. Shared Grass Grid ([실행별 | 일별]) & History Table Renderer
// ==========================================================================
function setGrassMode(scope, mode) {
  if (scope === 'scn') {
    WS_STATE.scnGrassMode = mode;
    document.getElementById('scnGrassBtnRun')?.classList.toggle('active', mode === 'run');
    document.getElementById('scnGrassBtnDay')?.classList.toggle('active', mode === 'daily');
    const scn = getActiveScenarioObj();
    if (scn) renderScenarioLastRunAndHistory(scn);
  } else if (scope === 'dash') {
    WS_STATE.dashGrassMode = mode;
    document.getElementById('dashGrassBtnRun')?.classList.toggle('active', mode === 'run');
    document.getElementById('dashGrassBtnDay')?.classList.toggle('active', mode === 'daily');
    if (WS_STATE.dashData) renderProjectDashboardGrass(WS_STATE.dashData);
  } else if (scope === 'hist') {
    WS_STATE.histGrassMode = mode;
    document.getElementById('histGrassBtnRun')?.classList.toggle('active', mode === 'run');
    document.getElementById('histGrassBtnDay')?.classList.toggle('active', mode === 'daily');
    loadHistoryData();
  }
}

function buildGrassCellsHtml(records, mode = 'run') {
  const totalSlots = 52; // Original 52-Bar Quality Pulse Waveform
  let items = [];

  if (mode === 'daily') {
    const byDay = {};
    (records || []).slice().reverse().forEach(r => {
      const d = String(r.timestamp || '').slice(0, 10);
      if (!d) return;
      if (!byDay[d]) byDay[d] = { date: d, pass: 0, fail: 0, stopped: 0, defTotal: 0, lastRunId: '' };
      const dc = (r.summary && r.summary.total) || 0;
      byDay[d].defTotal += dc;
      if (r.stopped) byDay[d].stopped++;
      else if (dc === 0) byDay[d].pass++;
      else byDay[d].fail++;
      byDay[d].lastRunId = r.run_id || String(r.timestamp || '').replace(/[\s:]/g, '');
    });
    items = Object.values(byDay).slice(-totalSlots).map(d => ({
      cls: d.fail > 0 ? 'fail' : (d.pass > 0 ? 'pass' : 'stopped'),
      heightPct: d.fail > 0 ? Math.min(100, 48 + d.defTotal * 6) : (d.pass > 0 ? 76 : 38),
      tip: `${d.date} | 무결점 ${d.pass}회 · 결함발견 ${d.fail}회 (총 결함 ${d.defTotal}건)`,
      runId: d.lastRunId,
    }));
  } else {
    items = (records || []).slice(0, totalSlots).reverse().map(r => {
      const defCnt = (r.summary && r.summary.total) || 0;
      const cls = r.stopped ? 'stopped' : (defCnt === 0 ? 'pass' : 'fail');
      const runId = r.run_id || String(r.timestamp || '').replace(/[\s:]/g, '');
      const heightPct = r.stopped ? 36 : (defCnt === 0 ? 74 : Math.min(100, 46 + defCnt * 7));
      return {
        cls,
        heightPct,
        tip: `${r.timestamp || ''} | ${r.scenario_name || ((r.urls || [])[0] || '')} | ${r.stopped ? '중단됨' : (defCnt === 0 ? '무결점 통과' : `결함 ${defCnt}건`)}`,
        runId,
      };
    });
  }

  const emptyCnt = Math.max(0, totalSlots - items.length);
  let html = '';
  for (let i = 0; i < emptyCnt; i++) {
    html += '<div class="pulse-bar-col"><div class="pulse-bar-fill idle"></div></div>';
  }
  items.forEach(it => {
    const click = it.runId ? `onclick="openRunDetailView('${escapeHtml(it.runId)}')"` : '';
    html += `<div class="pulse-bar-col" title="${escapeHtml(it.tip)}" ${click}><div class="pulse-bar-fill ${it.cls}" style="height:${it.heightPct}%;"></div></div>`;
  });
  return html;
}

function renderScopedGrassAndTable(records, ids) {
  const list = records || [];
  const total = list.length;
  const stoppedCnt = list.filter(r => r.stopped).length;
  const passCnt = list.filter(r => !r.stopped && (!r.summary || (r.summary.total || 0) === 0)).length;
  const failCnt = Math.max(0, total - passCnt - stoppedCnt);
  const rate = total > 0 ? Math.round((passCnt / total) * 100) : 0;

  const setTxt = (id, v) => { const el = document.getElementById(id); if (el) el.innerText = v; };
  setTxt(ids.totalPillId, `총 ${total} 건`);
  setTxt(ids.passCntId, passCnt);
  setTxt(ids.failCntId, failCnt);
  setTxt(ids.rateTxtId, rate + '%');
  setTxt(ids.totalNumId, total);
  const bar = document.getElementById(ids.rateBarId);
  if (bar) bar.style.width = rate + '%';

  const gEl = document.getElementById(ids.gridId);
  if (gEl) gEl.innerHTML = buildGrassCellsHtml(list, ids.mode || 'run');

  const tb = document.getElementById(ids.tbodyId);
  if (!tb) return;
  if (list.length === 0) {
    tb.innerHTML = '<tr><td colspan="6" style="text-align:center; padding:22px; color:var(--text-muted);">실행 기록이 없습니다.</td></tr>';
    return;
  }

  tb.innerHTML = list.slice(0, 60).map(rec => {
    const defTotal = (rec.summary && rec.summary.total) || 0;
    const runId = rec.run_id || String(rec.timestamp || '').replace(/[\s:]/g, '');
    const statusHtml = rec.stopped
      ? `<span style="color:#8b94a5; font-weight:700;">● 중단</span>`
      : (defTotal === 0
          ? `<span style="color:#3fb950; font-weight:700;">● 성공</span>`
          : `<span style="color:#e5534b; font-weight:700;">● 실패 <span style="font-size:11px; color:var(--text-muted);">(${defTotal}건)</span></span>`);
    const envTxt = rec.device === 'mobile' ? 'Chrome Mobile 390×844' : (rec.device === 'both' ? 'Chrome PC + Mobile' : 'Chrome 1280×720');
    const scnTitle = rec.scenario_name || ((rec.urls && rec.urls[0]) ? rec.urls[0].replace(/^https?:\/\/(www\.)?samsung\.com/, '') : '-');
    return `
      <tr style="cursor:pointer;" onclick="openRunDetailView('${escapeHtml(runId)}')">
        <td>${statusHtml}</td>
        <td style="font-weight:600;">${escapeHtml((rec.timestamp || '-').slice(5, 16))} <span style="font-size:11px; color:var(--text-muted); font-weight:400;">(${wsRelativeTime(rec.timestamp)})</span></td>
        <td>${escapeHtml(scnTitle)}</td>
        <td style="color:var(--text-muted);">${escapeHtml(rec.run_type || '수동')}</td>
        <td style="color:var(--text-muted);">${envTxt}</td>
        <td onclick="event.stopPropagation();">
          <button type="button" class="ws-btn" style="padding:3px 9px; font-size:11px;" onclick="openRunDetailView('${escapeHtml(runId)}')"><i class="fa-regular fa-file-lines"></i> 상세 보기</button>
        </td>
      </tr>
    `;
  }).join('');
}

// ==========================================================================
// 6. Project Dashboard (6 KPIs, Grass, 3 SVG Charts, Expandable Table, Priority Bugs)
// ==========================================================================
async function loadProjectDashboard() {
  try {
    const url = `/api/ws/project_dashboard?days=${WS_STATE.dashDays}&run_type=${encodeURIComponent(WS_STATE.dashRunType)}`;
    const r = await fetch(url);
    const data = await r.json();
    if (data.status !== 'success') return;
    WS_STATE.dashData = data;

    const k = data.kpi || {};
    document.getElementById('dKpiTotal').innerText = k.total_runs || 0;
    document.getElementById('dKpiPass').innerText = k.pass_runs || 0;
    document.getElementById('dKpiPassSub').innerText = `성공률 ${k.pass_rate || 0}%`;
    document.getElementById('dKpiFail').innerText = k.fail_runs || 0;
    document.getElementById('dKpiFailSub').innerText = `실패율 ${k.fail_rate || 0}%`;
    document.getElementById('dKpiSched').innerText = k.active_schedules || 0;
    document.getElementById('dKpiScn').innerText = k.active_scenarios || 0;
    document.getElementById('dKpiBugs').innerText = k.watching_bugs || 0;
    document.getElementById('dKpiBugsSub').innerText = `해결됨 ${k.resolved_bugs || 0} · 종료 ${k.closed_bugs || 0}`;

    renderProjectDashboardGrass(data);
    renderDashTrendChart(data.trend_series || []);
    renderDashDonut('dashKindDonut', data.bug_kind_counts || [], ['#4c82d6', '#3fb950', '#c69026', '#d9655d', '#8b7ec8', '#6e7681'], '검출 내역 없음');
    const bsc = data.bug_status_counts || {};
    renderDashDonut('dashBugStatusDonut', [
      { label: '미확인 검토', count: bsc.backlog || 0 },
      { label: '실제 버그 확정', count: bsc.open || 0 },
      { label: '해결 완료', count: bsc.resolved || 0 },
      { label: '제외·버그아님', count: bsc.closed || 0 },
    ], ['#7d8594', '#e5534b', '#3fb950', '#3d4452'], '버그 없음');

    renderDashScenarioGroups(data.scenario_groups || []);
    renderDashPriorityBugs(data.priority_bugs || []);
  } catch (e) {
    console.warn('[Dash] Load error:', e);
  }
}

function setDashFilter(days, runType) {
  if (days !== null && days !== undefined) WS_STATE.dashDays = Number(days);
  if (runType !== null && runType !== undefined) WS_STATE.dashRunType = runType;
  loadProjectDashboard();
}

function renderProjectDashboardGrass(data) {
  const runs = data.runs || [];
  const total = runs.length;
  const pass = runs.filter(r => !r.stopped && (!r.summary || (r.summary.total || 0) === 0)).length;
  const fail = runs.filter(r => !r.stopped && r.summary && (r.summary.total || 0) > 0).length;
  const rate = total > 0 ? Math.round((pass / total) * 100) : 0;

  document.getElementById('dashGrassTotalPill').innerText = `총 ${total} 건`;
  document.getElementById('dashGrassPassCnt').innerText = pass;
  document.getElementById('dashGrassFailCnt').innerText = fail;
  document.getElementById('dashGrassRateTxt').innerText = `${rate}%`;
  document.getElementById('dashExecGrassGrid').innerHTML = buildGrassCellsHtml(runs, WS_STATE.dashGrassMode);
}

function renderDashTrendChart(series) {
  const wrap = document.getElementById('dashTrendSvgWrap');
  if (!wrap) return;
  if (!series || series.length === 0) {
    wrap.innerHTML = `<div class="ssq-dotted-canvas" style="height:155px; border-radius:7px; display:flex; align-items:center; justify-content:center; font-size:12px; color:var(--text-muted);">기간 내 실행 데이터가 없습니다</div>`;
    return;
  }
  const w = 420, h = 150, padL = 32, padR = 14, padT = 14, padB = 26;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const pts = series.map((d, i) => {
    const x = padL + (series.length === 1 ? plotW / 2 : (i / (series.length - 1)) * plotW);
    const y = padT + plotH - ((d.rate || 0) / 100) * plotH;
    return { x, y, ...d };
  });
  const linePath = pts.map((p, i) => `${i === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
  const areaPath = `${linePath} L${pts[pts.length - 1].x.toFixed(1)},${padT + plotH} L${pts[0].x.toFixed(1)},${padT + plotH} Z`;

  wrap.innerHTML = `
    <svg viewBox="0 0 ${w} ${h}" style="width:100%; height:155px; overflow:visible;">
      <defs>
        <linearGradient id="ssqTrendGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#3fb950" stop-opacity="0.22"/>
          <stop offset="100%" stop-color="#3fb950" stop-opacity="0.0"/>
        </linearGradient>
      </defs>
      <line x1="${padL}" y1="${padT}" x2="${w - padR}" y2="${padT}" stroke="#252b36" stroke-dasharray="3,3"/>
      <line x1="${padL}" y1="${padT + plotH / 2}" x2="${w - padR}" y2="${padT + plotH / 2}" stroke="#252b36" stroke-dasharray="3,3"/>
      <line x1="${padL}" y1="${padT + plotH}" x2="${w - padR}" y2="${padT + plotH}" stroke="#2b3240"/>
      <text x="2" y="${padT + 4}" fill="#7d8594" font-size="10">100%</text>
      <text x="6" y="${padT + plotH / 2 + 3}" fill="#7d8594" font-size="10">50%</text>
      <text x="12" y="${padT + plotH + 3}" fill="#7d8594" font-size="10">0%</text>
      ${pts.length > 1 ? `<path d="${areaPath}" fill="url(#ssqTrendGrad)"/>` : ''}
      <path d="${linePath}" fill="none" stroke="#3fb950" stroke-width="2"/>
      ${pts.map(p => `
        <circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="3.5" fill="#1a1e26" stroke="#3fb950" stroke-width="2">
          <title>${p.full_date}: 성공률 ${p.rate}% (${p.pass}/${p.total}회)</title>
        </circle>
      `).join('')}
      ${pts.filter((_, idx) => idx === 0 || idx === pts.length - 1 || idx === Math.floor(pts.length / 2)).map(p => `
        <text x="${p.x.toFixed(1)}" y="${h - 6}" fill="#7d8594" font-size="10" text-anchor="middle">${p.date}</text>
      `).join('')}
    </svg>
  `;
}

function renderDashDonut(containerId, items, palette, emptyLabel) {
  const wrap = document.getElementById(containerId);
  if (!wrap) return;
  const active = (items || []).filter(x => x.count > 0);
  const total = active.reduce((acc, x) => acc + x.count, 0);

  if (total === 0) {
    wrap.innerHTML = `<div class="ssq-dotted-canvas" style="height:155px; width:100%; border-radius:7px; display:flex; align-items:center; justify-content:center; font-size:12px; color:var(--text-muted);">${emptyLabel}</div>`;
    return;
  }

  const r = 46, cx = 60, cy = 60, circ = 2 * Math.PI * r;
  let offset = 0;
  const circles = active.map((it, idx) => {
    const frac = it.count / total;
    const len = frac * circ;
    const color = palette[idx % palette.length];
    const seg = `<circle cx="${cx}" cy="${cy}" r="${r}" fill="transparent" stroke="${color}" stroke-width="14" stroke-dasharray="${len.toFixed(2)} ${(circ - len).toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 ${cx} ${cy})"><title>${escapeHtml(it.label)}: ${it.count}건</title></circle>`;
    offset += len;
    return seg;
  }).join('');

  const legend = (items || []).slice(0, 5).map((it, idx) => {
    const color = palette[idx % palette.length];
    return `
      <div class="donut-legend-row">
        <span style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap;"><span class="donut-dot" style="background:${color};"></span>${escapeHtml(it.label)}</span>
        <strong style="color:var(--text); font-size:11.5px;">${it.count}</strong>
      </div>
    `;
  }).join('');

  wrap.innerHTML = `
    <div class="donut-wrap">
      <svg width="120" height="120" viewBox="0 0 120 120" style="flex-shrink:0;">
        <circle cx="${cx}" cy="${cy}" r="${r}" fill="transparent" stroke="#252b36" stroke-width="14"/>
        ${circles}
        <text x="${cx}" y="${cy - 2}" text-anchor="middle" fill="#d5d9e2" font-size="16" font-weight="800">${total}</text>
        <text x="${cx}" y="${cy + 13}" text-anchor="middle" fill="#7d8594" font-size="9.5">전체 건수</text>
      </svg>
      <div class="donut-legend">${legend}</div>
    </div>
  `;
}

function renderDashScenarioGroups(groups) {
  const tb = document.getElementById('dashScenarioGroupBody');
  if (!tb) return;
  if (!groups || groups.length === 0) {
    tb.innerHTML = '<tr><td colspan="5" style="text-align:center; padding:22px; color:var(--text-muted);">기간 내 실행된 시나리오 결과가 없습니다.</td></tr>';
    return;
  }

  let html = '';
  groups.forEach((g, idx) => {
    const gKey = g.group_key || ('g_' + idx);
    const isExp = WS_STATE.expandedDashGroups.has(gKey);
    html += `
      <tr class="scn-group-row" onclick="toggleDashGroupRow('${escapeHtml(gKey)}')">
        <td style="font-weight:700; color:var(--text);">
          <i class="fa-solid fa-chevron-${isExp ? 'down' : 'right'}" style="font-size:10px; width:14px; color:var(--text-muted);"></i>
          ${escapeHtml(g.scenario_name)}
        </td>
        <td>${g.total}회 <span style="font-size:11px; color:var(--text-muted);">(성공 ${g.pass} · 실패 ${g.fail})</span></td>
        <td>
          <span class="scn-rate-bar-bg"><span class="scn-rate-bar-fill" style="width:${g.pass_rate}%; background:${g.pass_rate >= 80 ? '#3fb950' : (g.pass_rate >= 50 ? '#c69026' : '#e5534b')};"></span></span>
          <strong style="font-size:12px;">${g.pass_rate}%</strong>
        </td>
        <td style="color:var(--text-muted); font-size:12px;">${escapeHtml((g.last_timestamp || '-').slice(0, 16))}</td>
        <td onclick="event.stopPropagation();">
          ${g.scenario_id ? `<button type="button" class="ws-btn" style="padding:3px 8px; font-size:11px;" onclick="switchTab('tabQA'); selectScenarioWorkspace('${escapeHtml(g.scenario_id)}');">시나리오 열기</button>` : '-'}
        </td>
      </tr>
      <tr class="scn-subruns-row ${isExp ? 'open' : ''}">
        <td colspan="5" style="padding:0; background:#14181f;">
          <div style="padding:8px 16px 10px 32px; display:flex; flex-direction:column; gap:5px;">
            ${(g.runs || []).map(r => {
              const defCnt = (r.summary && r.summary.total) || 0;
              const runId = r.run_id || String(r.timestamp || '').replace(/[\s:]/g, '');
              const u0 = ((r.urls || [])[0] || '-');
              return `
                <div style="display:flex; align-items:center; justify-content:space-between; gap:10px; padding:6px 10px; background:#191e27; border:1px solid #252b36; border-radius:6px; font-size:12px; cursor:pointer;" onclick="openRunDetailView('${escapeHtml(runId)}')">
                  <div style="display:flex; align-items:center; gap:10px; min-width:0; flex:1;">
                    <span style="color:${r.stopped ? '#8b94a5' : (defCnt === 0 ? '#3fb950' : '#e5534b')}; font-weight:700;">● ${r.stopped ? '중단' : (defCnt === 0 ? '성공' : `실패(${defCnt})`)}</span>
                    <span style="color:var(--text-muted);">${escapeHtml((r.timestamp || '').slice(0, 16))}</span>
                    <span class="scn-meta-pill" style="padding:1px 6px;">${escapeHtml(r.run_type || '수동')}</span>
                    <span style="color:var(--text); overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${escapeHtml(u0)}</span>
                  </div>
                  <span style="font-size:11px; color:#6ca0dc;">결과 상세 →</span>
                </div>
              `;
            }).join('')}
          </div>
        </td>
      </tr>
    `;
  });
  tb.innerHTML = html;
}

function toggleDashGroupRow(gKey) {
  if (WS_STATE.expandedDashGroups.has(gKey)) WS_STATE.expandedDashGroups.delete(gKey);
  else WS_STATE.expandedDashGroups.add(gKey);
  if (WS_STATE.dashData) renderDashScenarioGroups(WS_STATE.dashData.scenario_groups || []);
}

function renderDashPriorityBugs(bugs) {
  const wrap = document.getElementById('dashPriorityBugsWrap');
  if (!wrap) return;
  if (!bugs || bugs.length === 0) {
    wrap.innerHTML = `<div class="ssq-dotted-canvas" style="padding:22px; border-radius:7px; text-align:center; font-size:12px; color:var(--text-muted);">미해결/백로그 버그가 없습니다.</div>`;
    return;
  }
  wrap.innerHTML = bugs.map(b => `
    <div style="display:flex; align-items:center; justify-content:space-between; gap:10px; padding:9px 12px; background:#151920; border:1px solid #262c36; border-radius:7px; cursor:pointer;" onclick="openBugDetailModal('${escapeHtml(b.bug_id)}')">
      <div style="display:flex; align-items:center; gap:8px; min-width:0; flex:1;">
        <span style="font-family:Consolas,monospace; font-size:11px; color:var(--text-muted);">${escapeHtml(b.bug_id)}</span>
        <span class="scn-meta-pill" style="padding:1px 6px; color:${b.priority === 'P0' || b.priority === 'P1' ? '#e5534b' : 'var(--text)'}; font-weight:700;">${escapeHtml(b.priority || 'P2')}</span>
        <span style="font-size:11px; color:${b.status === 'open' ? '#e5534b' : '#8b94a5'}; font-weight:700;">${b.status === 'open' ? '아직 있음' : '백로그'}</span>
        <span style="font-size:12.5px; font-weight:600; color:var(--text); overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${escapeHtml(b.title)}</span>
      </div>
      <span style="font-size:11px; color:var(--text-muted); white-space:nowrap;">${b.days_since_found || 1}일째 · ${b.confirm_count || 1}회 확인</span>
    </div>
  `).join('');
}

// ==========================================================================
// 7. Collections Tab (Batch Scenario Suites)
// ==========================================================================
function renderCollectionsTab() {
  const wrap = document.getElementById('wsCollectionsListWrap');
  if (!wrap) return;
  const cols = WS_STATE.collections || [];
  if (cols.length === 0) {
    wrap.innerHTML = `<div class="ssq-dotted-canvas" style="padding:36px; border-radius:10px; border:1px solid var(--card-border); text-align:center; color:var(--text-muted);">여러 시나리오를 묶어 한 번에 실행하는 첫 컬렉션을 생성해 보세요.</div>`;
    return;
  }
  wrap.innerHTML = cols.map(c => {
    const scns = c.scenarios_resolved || [];
    return `
      <div class="card" style="padding:16px 18px; margin-bottom:12px;">
        <div style="display:flex; align-items:flex-start; justify-content:space-between; gap:12px; flex-wrap:wrap;">
          <div>
            <div style="font-size:15px; font-weight:800; color:var(--text); display:flex; align-items:center; gap:8px;">
              <i class="fa-solid fa-layer-group" style="color:#8b94a5;"></i>
              <span>${escapeHtml(c.name)}</span>
              <span class="scn-meta-pill">시나리오 ${scns.length}개 · 총 URL ${c.total_urls || 0}개</span>
            </div>
            <div style="font-size:12.5px; color:var(--text-muted); margin-top:4px;">${escapeHtml(c.desc || '')}</div>
            <div style="display:flex; gap:6px; flex-wrap:wrap; margin-top:10px;">
              ${scns.map(s => `<span class="scn-meta-pill" style="color:var(--text);"><i class="fa-regular fa-file-lines"></i> ${escapeHtml(s.name)} (${(s.urls || []).length})</span>`).join('')}
            </div>
          </div>
          <div style="display:flex; gap:7px; align-items:center;">
            <button type="button" class="ws-btn" onclick="openCollectionModal('${escapeHtml(c.id)}')"><i class="fa-solid fa-pen"></i> 편집</button>
            <button type="button" class="ws-btn" onclick="deleteCollectionItem('${escapeHtml(c.id)}')"><i class="fa-regular fa-trash-can"></i></button>
            <button type="button" class="ws-btn primary-green" onclick="runCollectionNow('${escapeHtml(c.id)}')"><i class="fa-solid fa-play"></i> 컬렉션 실행</button>
          </div>
        </div>
      </div>
    `;
  }).join('');
}

function openCollectionModal(editId = '') {
  const modal = document.getElementById('wsCollectionModal');
  const chkWrap = document.getElementById('colModalScenariosList');
  if (!modal || !chkWrap) return;

  const editing = editId ? WS_STATE.collections.find(c => c.id === editId) : null;
  document.getElementById('colModalEditId').value = editing ? editing.id : '';
  document.getElementById('colModalName').value = editing ? editing.name : '';
  document.getElementById('colModalDesc').value = editing ? editing.desc : '';
  const selectedSet = new Set(editing ? (editing.scenario_ids || []) : []);

  chkWrap.innerHTML = WS_STATE.scenarios.map(s => `
    <label class="scn-check-row" style="padding:7px 10px; background:#14181f; border:1px solid #252b36; border-radius:6px; margin-bottom:5px;">
      <input type="checkbox" class="col-scn-chk" value="${escapeHtml(s.id)}" ${selectedSet.has(s.id) ? 'checked' : ''}>
      <div>
        <div style="font-size:12.5px; font-weight:700; color:var(--text);">${escapeHtml(s.name)}</div>
        <div style="font-size:11px; color:var(--text-muted);">대상 URL ${(s.urls || []).length}개 · ${escapeHtml((s.device || 'desktop').toUpperCase())}</div>
      </div>
    </label>
  `).join('');

  modal.style.display = 'flex';
}

async function submitCollectionModal() {
  const name = document.getElementById('colModalName').value.trim();
  const desc = document.getElementById('colModalDesc').value.trim();
  const sids = Array.from(document.querySelectorAll('.col-scn-chk:checked')).map(el => el.value);
  if (!name || sids.length === 0) {
    showToast('컬렉션 이름과 포함할 시나리오(1개 이상)를 선택해 주세요.', 'warning');
    return;
  }
  await fetch('/api/ws/collections', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      id: document.getElementById('colModalEditId').value || '',
      name,
      desc,
      scenario_ids: sids,
    }),
  });
  document.getElementById('wsCollectionModal').style.display = 'none';
  showToast('컬렉션이 저장되었습니다.', 'success');
  loadWorkspaceBootstrap(true);
}

async function deleteCollectionItem(cid) {
  if (!confirm('이 컬렉션을 삭제하시겠습니까? (개별 시나리오는 유지됩니다)')) return;
  await fetch(`/api/ws/collections/${encodeURIComponent(cid)}`, { method: 'DELETE' });
  loadWorkspaceBootstrap(true);
}

function runCollectionNow(cid) {
  const col = WS_STATE.collections.find(c => c.id === cid);
  if (!col || !col.merged_urls || col.merged_urls.length === 0) {
    showToast('컬렉션에 실행할 URL이 없습니다.', 'warning');
    return;
  }
  switchTab('tabQA');
  startQA({
    urls: col.merged_urls,
    scenario_id: col.scenario_ids[0] || '',
    scenario_name: `[컬렉션] ${col.name}`,
    run_type: '컬렉션',
  });
}

// ==========================================================================
// 8. 4-Column Bug Kanban Board & 2-Column Bug Detail Modal
// ==========================================================================
function setKanbanQuickFilter(f) {
  WS_STATE.kanbanQuickFilter = f;
  WS_STATE.queueScrollTop.global = 0;
  const prevQ = document.getElementById('triageQueue_global');
  if (prevQ) prevQ.scrollTop = 0;
  ['all', 'mine', 'unassigned', 'nojira'].forEach(k => {
    document.getElementById('kbFilter_' + k)?.classList.toggle('active', k === f);
  });
  renderKanbanBoard();
}

function renderKanbanBoard() {
  const scnSel = document.getElementById('kbScenarioSelect');
  if (scnSel) {
    const curVal = WS_STATE.kanbanScnFilter || 'all';
    scnSel.innerHTML = `<option value="all">시나리오 전체</option>` +
      WS_STATE.scenarios.map(s => `<option value="${escapeHtml(s.id)}" ${s.id === curVal ? 'selected' : ''}>${escapeHtml(s.name)}</option>`).join('');
  }

  const q = ((document.getElementById('kbSearchInput') || {}).value || '').trim().toLowerCase();
  const myName = ((currentAuth.profile || {}).name || '').trim();

  // Update Global Inspector PC / MO device filter counts & mount if needed
  let devFilterSeg = document.getElementById('kbDeviceFilterSeg');
  if (!devFilterSeg) {
    const anchorBtn = document.getElementById('kbFilter_nojira');
    if (anchorBtn && anchorBtn.parentElement) {
      devFilterSeg = document.createElement('span');
      devFilterSeg.id = 'kbDeviceFilterSeg';
      devFilterSeg.style.cssText = 'display:inline-flex; align-items:center; gap:4px; margin-left:4px; padding-left:8px; border-left:1px solid #28303e;';
      anchorBtn.parentElement.appendChild(devFilterSeg);
    }
  }
  if (devFilterSeg) {
    const activeNonClosed = (WS_STATE.bugs || []).filter(b => b.status !== 'closed');
    const gPcCnt = activeNonClosed.filter(b => wsBugDeviceMeta(b).hasPc).length;
    const gMoCnt = activeNonClosed.filter(b => wsBugDeviceMeta(b).hasMo).length;
    const kdf = WS_STATE.kanbanDeviceFilter || 'all';
    devFilterSeg.innerHTML = `
      <button type="button" class="filter-chip-btn ${kdf === 'all' ? 'active' : ''}" data-kdev="all" onclick="setKanbanDeviceFilter('all')">기기 전체</button>
      <button type="button" class="filter-chip-btn ${kdf === 'desktop' ? 'active' : ''}" data-kdev="desktop" onclick="setKanbanDeviceFilter('desktop')"><i class="fa-solid fa-desktop" style="font-size:10px; color:#93c5fd;"></i> PC ${gPcCnt}</button>
      <button type="button" class="filter-chip-btn ${kdf === 'mobile' ? 'active' : ''}" data-kdev="mobile" onclick="setKanbanDeviceFilter('mobile')"><i class="fa-solid fa-mobile-screen" style="font-size:10px; color:#d8b4fe;"></i> MO ${gMoCnt}</button>
    `;
  }

  const filtered = (WS_STATE.bugs || []).filter(b => {
    if (WS_STATE.kanbanDeviceFilter && WS_STATE.kanbanDeviceFilter !== 'all') {
      const dm = wsBugDeviceMeta(b);
      if (WS_STATE.kanbanDeviceFilter === 'desktop' && !dm.hasPc) return false;
      if (WS_STATE.kanbanDeviceFilter === 'mobile' && !dm.hasMo) return false;
    }
    if (WS_STATE.kanbanQuickFilter === 'mine' && (!myName || b.assignee !== myName)) return false;
    if (WS_STATE.kanbanQuickFilter === 'unassigned' && b.assignee) return false;
    if (WS_STATE.kanbanQuickFilter === 'nojira' && b.jira_key) return false;
    if (WS_STATE.kanbanScnFilter !== 'all' && b.scenario_id !== WS_STATE.kanbanScnFilter) return false;
    if (WS_STATE.kanbanPrioFilter !== 'all' && b.priority !== WS_STATE.kanbanPrioFilter) return false;
    if (q) {
      const hay = `${b.bug_id} ${b.title} ${b.detail_kr} ${b.page_url} ${b.bug_kind} ${b.assignee}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  // Primary Split Inspector Mount inside Global Issue Inspector Tab
  const globalTabsEl = document.getElementById('kbGlobalStatusTabs');
  const globalSplitEl = document.getElementById('kbGlobalSplitMount');
  if (globalTabsEl && globalSplitEl) {
    const prevGlobalQ = document.getElementById('triageQueue_global');
    const savedGlobalScroll = prevGlobalQ ? prevGlobalQ.scrollTop : (WS_STATE.queueScrollTop.global || 0);
    const builtGlobal = buildTriageTabsAndSplitHtml('global', filtered, WS_STATE.globalTriageTab || 'all', WS_STATE.globalSelectedBugId);
    WS_STATE.globalSelectedBugId = builtGlobal.resolvedSelectedId;
    globalTabsEl.innerHTML = builtGlobal.tabsHtml;
    globalSplitEl.innerHTML = builtGlobal.splitHtml;
    const nextGlobalQ = document.getElementById('triageQueue_global');
    if (nextGlobalQ && savedGlobalScroll > 0) {
      nextGlobalQ.scrollTop = savedGlobalScroll;
      WS_STATE.queueScrollTop.global = nextGlobalQ.scrollTop;
    }
  }

  const cols = { backlog: [], open: [], resolved: [], closed: [] };
  filtered.forEach(b => {
    const st = cols[b.status] ? b.status : 'backlog';
    cols[st].push(b);
  });

  const emptyMeta = {
    backlog: { icon: 'fa-solid fa-inbox', text: '새로 발견된 것이 없습니다' },
    open: { icon: 'fa-regular fa-circle-check', text: '확정된 미해결 버그가 없습니다' },
    resolved: { icon: 'fa-regular fa-circle-check', text: '비어 있음' },
    closed: { icon: 'fa-solid fa-box-archive', text: '비어 있음' },
  };

  ['backlog', 'open', 'resolved', 'closed'].forEach(st => {
    const cntEl = document.getElementById('kbCount_' + st);
    const bodyEl = document.getElementById('kbCol_' + st);
    if (cntEl) cntEl.innerText = cols[st].length;
    if (bodyEl) {
      const em = emptyMeta[st] || emptyMeta.backlog;
      bodyEl.innerHTML = cols[st].length > 0
        ? cols[st].map(buildSyncEtaBugCardHtml).join('')
        : `<div class="scn-wcol-empty"><i class="${em.icon}"></i><span>${em.text}</span></div>`;
    }
  });
}

async function quickBugVerdict(bugId, verdict, explicitAddIgnore) {
  WS_STATE.openBugCardMenuId = '';
  if (verdict === 'not_bug' && typeof explicitAddIgnore === 'undefined') {
    openNotBugChoiceModal(bugId);
    return;
  }
  if (typeof rememberNextTriageNeighbor === 'function') rememberNextTriageNeighbor(bugId);
  const addIgnore = !!explicitAddIgnore;
  const r = await fetch(`/api/ws/bugs/${encodeURIComponent(bugId)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ verdict, add_ignore_rule: addIgnore }),
  });
  const res = await r.json();
  if (res.status === 'success') {
    showToast(verdict === 'real_bug' ? '🔴 [실제 버그 확정] 상태로 분류되었습니다.' : '⚪ [버그 아님 · 제외] 처리되었습니다.', 'info');
    loadIgnoreBadgeCount();
    await loadWorkspaceBootstrap(true);
    if (WS_STATE.activeBugModalId === bugId) openBugDetailModal(bugId);
  }
}

function reverifySingleBugNow(bugId) {
  const b = (WS_STATE.bugs || []).find(x => x.bug_id === bugId);
  if (!b || !b.page_url) {
    showToast('재검증할 대상 URL 정보가 없습니다.', 'warning');
    return;
  }
  const devMeta = wsBugDeviceMeta(b);
  const devIcon = devMeta.key === 'both' ? '⚡' : (devMeta.key === 'mobile' ? '📱' : '🖥');
  showToast(`${devIcon} [${devMeta.full}] 환경으로 ${b.bug_id} 재확인을 시작합니다.`, 'info');
  switchTab('tabQA');
  startQA({
    urls: [b.page_url],
    device: devMeta.key,
    scenario_id: b.scenario_id || '',
    scenario_name: b.scenario_name || `재검증 (${b.bug_id})`,
    run_type: '수동',
  });
}

function openBugJiraDrawer(bugId) {
  const b = (WS_STATE.bugs || []).find(x => x.bug_id === bugId);
  if (!b) return;
  pendingJiraExactSig = b.exact_sig || '';
  document.getElementById('drawerJiraUrl').value = b.location_url || b.page_url || '';
  document.getElementById('drawerJiraSummary').value = b.title || '';
  document.getElementById('drawerJiraDesc').value = b.jira_full || b.detail_kr || '';
  document.getElementById('drawerJiraMsg').innerText = '';
  document.getElementById('jiraSlideDrawer').classList.add('open');
}

function openBugDetailModal(bugId) {
  const b = (WS_STATE.bugs || []).find(x => x.bug_id === bugId);
  if (!b) return;
  WS_STATE.activeBugModalId = bugId;
  const devMeta = wsBugDeviceMeta(b);

  document.getElementById('bmBugId').innerHTML = `${escapeHtml(b.bug_id)} · ${devMeta.badgeHtml} · ${escapeHtml(b.bug_kind || 'UI 결함')}`;
  document.getElementById('bmTitle').innerText = b.title || '-';
  document.getElementById('bmDetailKr').innerText = b.detail_kr || '';

  const uLink = document.getElementById('bmPageUrl');
  uLink.innerText = b.page_url || '-';
  uLink.onclick = () => { if (b.location_url || b.page_url) openLiveUrl(b.location_url || b.page_url); return false; };

  const snapWrap = document.getElementById('bmSnapshotWrap');
  if (b.img_src && (b.img_src.startsWith('http') || b.img_src.startsWith('/reports/'))) {
    snapWrap.style.display = 'block';
    snapWrap.innerHTML = `
      <div style="font-size:11.5px; font-weight:700; color:var(--text-muted); margin-bottom:5px;">결함 부위 캡처 / 대상 이미지</div>
      <a href="${escapeHtml(b.img_src)}" target="_blank"><img src="${escapeHtml(b.img_src)}" style="max-height:185px; max-width:100%; border-radius:6px; border:1px solid #384152;" onerror="this.parentElement.parentElement.style.display='none'"></a>
    `;
  } else {
    snapWrap.style.display = 'none';
    snapWrap.innerHTML = '';
  }

  document.getElementById('bmMetaLoc').innerText = [b.section_title, b.position_str, b.component].filter(Boolean).join(' · ') || '페이지 본문 영역';
  document.getElementById('bmStatusSelect').value = b.status || 'backlog';
  document.getElementById('bmPrioSelect').value = b.priority || 'P2';
  document.getElementById('bmAssigneeInput').value = b.assignee || '';
  document.getElementById('bmDueDateInput').value = b.due_date || '';
  document.getElementById('bmScenarioLabel').innerText = b.scenario_name || '빠른 URL 검사';

  // Activities & Comments
  const actEl = document.getElementById('bmActivitiesWrap');
  actEl.innerHTML = (b.activities || []).slice().reverse().map(a => `
    <div style="font-size:11.5px; color:var(--text-muted); padding:4px 0; border-bottom:1px dashed #222732;">
      <strong style="color:var(--text);">${escapeHtml(a.actor || 'QA')}</strong> · ${escapeHtml(a.text)} <span style="float:right; font-size:10.5px;">${escapeHtml((a.at || '').slice(5, 16))}</span>
    </div>
  `).join('');

  const cmtEl = document.getElementById('bmCommentsWrap');
  const cmts = b.comments || [];
  cmtEl.innerHTML = cmts.length === 0
    ? '<div style="font-size:11.5px; color:var(--text-muted); padding:8px 0;">등록된 코멘트가 없습니다. (@이름 으로 멘션 가능)</div>'
    : cmts.map(c => `
        <div style="background:#14181f; border:1px solid #252b36; border-radius:6px; padding:8px 10px; margin-bottom:6px;">
          <div style="display:flex; justify-content:space-between; font-size:11px; color:var(--text-muted); margin-bottom:3px;">
            <strong style="color:var(--text);">${escapeHtml(c.author)}</strong>
            <span>${escapeHtml((c.created_at || '').slice(5, 16))}</span>
          </div>
          <div style="font-size:12.5px; color:var(--text); white-space:pre-wrap;">${escapeHtml(c.text)}</div>
        </div>
      `).join('');

  document.getElementById('wsBugDetailModal').style.display = 'flex';
}

async function saveBugModalFields() {
  const bugId = WS_STATE.activeBugModalId;
  if (!bugId) return;
  const patch = {
    status: document.getElementById('bmStatusSelect').value,
    priority: document.getElementById('bmPrioSelect').value,
    assignee: document.getElementById('bmAssigneeInput').value.trim(),
    due_date: document.getElementById('bmDueDateInput').value,
  };
  const r = await fetch(`/api/ws/bugs/${encodeURIComponent(bugId)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(patch),
  });
  const res = await r.json();
  if (res.status === 'success') {
    showToast('버그 상태 및 담당자 정보가 업데이트되었습니다.', 'success');
    await loadWorkspaceBootstrap(true);
    openBugDetailModal(bugId);
  }
}

async function submitBugComment() {
  const bugId = WS_STATE.activeBugModalId;
  const inp = document.getElementById('bmCommentInput');
  const txt = (inp.value || '').trim();
  if (!bugId || !txt) return;
  const r = await fetch(`/api/ws/bugs/${encodeURIComponent(bugId)}/comments`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text: txt }),
  });
  const res = await r.json();
  if (res.status === 'success') {
    inp.value = '';
    await loadWorkspaceBootstrap(true);
    openBugDetailModal(bugId);
  }
}

// ==========================================================================
// 9. In-App Step-by-Step Execution History Detail View (tabRunDetail)
// ==========================================================================
async function openRunDetailView(runId) {
  if (!runId) return;
  try {
    const r = await fetch(`/api/ws/runs/${encodeURIComponent(runId)}`);
    const res = await r.json();
    if (res.status !== 'success' || !res.detail) {
      showToast('해당 실행 상세 기록을 찾을 수 없습니다.', 'warning');
      return;
    }
    WS_STATE.activeRunDetail = res.detail;
    WS_STATE.activeRunSubTab = 'summary';
    switchTab('tabRunDetail');
    renderRunDetailView();
  } catch (e) {
    showToast('상세 정보를 불러오는 중 오류가 발생했습니다.', 'error');
  }
}

function renderRunDetailView() {
  const d = WS_STATE.activeRunDetail;
  if (!d) return;

  const totDef = (d.summary && d.summary.total) || (d.defects || []).length || 0;
  const isPass = !d.stopped && totDef === 0;
  document.getElementById('rdTitle').innerText = d.scenario_name || '검증 실행 상세';
  document.getElementById('rdStatusBadge').innerHTML = d.stopped
    ? `<span style="color:#8b94a5; font-weight:800;">⏹ 사용자 중단</span>`
    : (isPass
        ? `<span style="color:#3fb950; font-weight:800;">✔ 성공 (무결점 통과)</span>`
        : `<span style="color:#e5534b; font-weight:800;">● 실패 (결함 ${totDef}건 검출)</span>`);

  document.getElementById('rdMetaLine').innerText =
    `실행 시각: ${d.timestamp || '-'}  ·  소요 시간: ${wsFormatDuration(d.duration_sec || 35)}  ·  환경: ${d.viewport_label || 'Chrome 1280×720'}  ·  타입: ${d.run_type || '수동'}`;

  const htmlBtn = document.getElementById('rdBtnHtmlReport');
  if (htmlBtn) {
    if (d.report_filename) {
      htmlBtn.style.display = 'inline-flex';
      htmlBtn.href = `/reports/${encodeURIComponent(d.report_filename)}`;
    } else {
      htmlBtn.style.display = 'none';
    }
  }

  // Render Steps Accordion Timeline
  const stepsWrap = document.getElementById('rdStepsContainer');
  stepsWrap.innerHTML = (d.steps || []).map((st, idx) => {
    const ok = st.status === 'pass';
    return `
      <div class="step-acc-item ${idx >= 2 && !ok ? 'open' : (idx === 0 ? 'open' : '')}" onclick="this.classList.toggle('open')">
        <div class="step-acc-head">
          <div style="display:flex; align-items:center; gap:10px;">
            <span style="color:${ok ? '#3fb950' : '#e5534b'}; font-size:13px;">${ok ? '✔' : '✖'}</span>
            <span style="font-family:Consolas,monospace; font-size:11px; color:var(--text-muted); background:#14181f; border:1px solid #262c36; padding:2px 6px; border-radius:4px;">STEP ${st.step_no}</span>
            <span style="color:var(--text);">${escapeHtml(st.title)}</span>
          </div>
          <div style="display:flex; align-items:center; gap:10px; font-size:12px; color:var(--text-muted);">
            <span>${st.duration_sec}s</span>
            <i class="fa-solid fa-chevron-down" style="font-size:11px;"></i>
          </div>
        </div>
        <div class="step-acc-body" onclick="event.stopPropagation();">
          ${(st.sub_checks || []).map(sc => `
            <div style="display:flex; align-items:center; justify-content:space-between; padding:5px 0; font-size:12px; gap:10px; flex-wrap:wrap;">
              <span><span style="color:${sc.ok ? '#3fb950' : '#e5534b'}; margin-right:7px;">${sc.ok ? '✔' : '✖'}</span>${escapeHtml(sc.name)}</span>
              <span style="display:inline-flex; align-items:center; gap:8px;">
                <span style="color:${sc.ok ? 'var(--text-muted)' : '#e5534b'}; font-size:11.5px;">${escapeHtml(sc.detail || '')}</span>
                ${sc.evidence_img ? `<button type="button" class="btn-copy-mini" style="padding:2px 8px; font-size:11px; color:#38bdf8; border-color:rgba(56,189,248,0.4);" onclick="openTriageImagePreviewModal('${escapeHtml(sc.evidence_img)}', '${escapeHtml(sc.name + ' · ' + (sc.detail || ''))}')"><i class="fa-solid fa-cart-shopping"></i> 카트 화면 보기</button>` : ''}
              </span>
            </div>
          `).join('')}
        </div>
      </div>
    `;
  }).join('');

  switchRunDetailSubTab(WS_STATE.activeRunSubTab);
}

function switchRunDetailSubTab(tab) {
  WS_STATE.activeRunSubTab = tab;
  ['summary', 'network', 'json', 'comments'].forEach(k => {
    document.getElementById('rdTabBtn_' + k)?.classList.toggle('active', k === tab);
  });
  const d = WS_STATE.activeRunDetail;
  const body = document.getElementById('rdSubTabBody');
  if (!d || !body) return;

  const netCntEl = document.getElementById('rdNetCountBadge');
  if (netCntEl) netCntEl.innerText = (d.network_entries || []).length;

  if (tab === 'summary') {
    const defs = d.defects || [];
    body.innerHTML = `
      <div style="background:#151920; border:1px solid #262c36; border-radius:8px; padding:13px 15px; margin-bottom:14px;">
        <div style="font-size:12px; font-weight:700; color:var(--text-muted); margin-bottom:5px;">실행 결과 요약 리뷰</div>
        <div style="font-size:13px; color:var(--text); line-height:1.55;">${escapeHtml(d.review_summary || '')}</div>
      </div>
      ${defs.length === 0
        ? `<div class="ssq-dotted-canvas" style="padding:26px; border-radius:8px; border:1px solid var(--card-border); text-align:center; color:#3fb950; font-weight:700;">✔ 검출된 결함이 없습니다.</div>`
        : `<div style="display:flex; flex-direction:column; gap:8px;">
            ${defs.map(df => `
              <div style="background:#151920; border:1px solid #262c36; border-radius:7px; padding:11px 14px; display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap;">
                <div style="min-width:0; flex:1;">
                  <div style="display:flex; align-items:center; gap:7px; margin-bottom:3px;">
                    <span class="defect-badge badge-${(df.severity || 'low').toLowerCase()}">${escapeHtml(df.severity || 'LOW')}</span>
                    <strong style="font-size:13px; color:var(--text);">${escapeHtml(df.jira_title || '')}</strong>
                  </div>
                  <div style="font-size:12px; color:var(--text-muted);">${escapeHtml(df.detail_kr || '')}</div>
                </div>
                <div style="display:flex; gap:6px;">
                  ${df.location_url ? `<button type="button" class="ws-btn" onclick="openLiveUrl('${escapeHtml(df.location_url)}')">위치 이동 ↗</button>` : ''}
                </div>
              </div>
            `).join('')}
          </div>`
      }
    `;
  } else if (tab === 'network') {
    const nets = d.network_entries || [];
    body.innerHTML = `
      <div style="overflow-x:auto;">
        <table class="history-table">
          <thead>
            <tr><th>구분</th><th>응답 상태</th><th>대상 URL</th><th>비고</th></tr>
          </thead>
          <tbody>
            ${nets.map(n => `
              <tr>
                <td><span class="scn-meta-pill">${escapeHtml(n.kind)}</span></td>
                <td style="font-family:Consolas,monospace; font-weight:700; color:${n.ok ? '#3fb950' : '#e5534b'};">${n.status}</td>
                <td style="max-width:440px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;"><a href="${escapeHtml(n.url)}" target="_blank" style="color:#6ca0dc; text-decoration:none;">${escapeHtml(n.url)}</a></td>
                <td style="color:var(--text-muted); font-size:12px;">${escapeHtml(n.note || '')}</td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
    `;
  } else if (tab === 'json') {
    const jsonStr = JSON.stringify(d, null, 2);
    body.innerHTML = `
      <div style="display:flex; justify-content:flex-end; margin-bottom:8px;">
        <button type="button" class="ws-btn" onclick="copyText(JSON.stringify(WS_STATE.activeRunDetail, null, 2), '실행 JSON 데이터가 복사되었습니다.')"><i class="fa-regular fa-copy"></i> JSON 복사</button>
      </div>
      <pre class="console-logs" style="height:320px;">${escapeHtml(jsonStr)}</pre>
    `;
  } else if (tab === 'comments') {
    const cmts = d.comments || [];
    body.innerHTML = `
      <div style="display:flex; gap:8px; margin-bottom:12px;">
        <input type="text" id="rdCommentInput" placeholder="이 실행 결과에 대한 팀 코멘트 입력 (@이름 멘션 가능)..." onkeydown="if(event.key==='Enter') submitRunDetailComment();">
        <button type="button" class="ws-btn primary-blue" onclick="submitRunDetailComment()">코멘트 등록</button>
      </div>
      <div style="display:flex; flex-direction:column; gap:7px;">
        ${cmts.length === 0
          ? '<div style="font-size:12px; color:var(--text-muted); padding:10px 0;">아직 작성된 코멘트가 없습니다.</div>'
          : cmts.map(c => `
              <div style="background:#151920; border:1px solid #262c36; border-radius:7px; padding:9px 12px;">
                <div style="display:flex; justify-content:space-between; font-size:11px; color:var(--text-muted); margin-bottom:3px;">
                  <strong style="color:var(--text);">${escapeHtml(c.author)}</strong>
                  <span>${escapeHtml(c.created_at || '')}</span>
                </div>
                <div style="font-size:12.5px; color:var(--text);">${escapeHtml(c.text)}</div>
              </div>
            `).join('')}
      </div>
    `;
  }
}

function rerunFromRunDetail() {
  const d = WS_STATE.activeRunDetail;
  if (!d || !d.urls || d.urls.length === 0) return;
  switchTab('tabQA');
  startQA({
    urls: d.urls,
    scenario_id: d.scenario_id || '',
    scenario_name: d.scenario_name || '재실행',
    run_type: '수동',
  });
}

async function submitRunDetailComment() {
  const d = WS_STATE.activeRunDetail;
  const inp = document.getElementById('rdCommentInput');
  const txt = (inp?.value || '').trim();
  if (!d || !txt) return;
  const r = await fetch(`/api/ws/runs/${encodeURIComponent(d.run_id)}/comments`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text: txt }),
  });
  const res = await r.json();
  if (res.status === 'success' && res.detail) {
    WS_STATE.activeRunDetail = res.detail;
    switchRunDetailSubTab('comments');
  }
}

// ==========================================================================
// 10. Scenario Step Record & Live Execution Log Inspector Modal
// ==========================================================================
let SREC_MODAL_STATE = {
  open: false,
  tab: 'all', // 'all' | 'action' | 'verify' | 'logs'
  selectedIdx: 0,
  steps: [],
  scnTitle: '',
  logsCache: [],
  statusInfo: { status: 'idle', progress: 0, current_stage: '대기 중' },
  pollTimer: null,
};

function ensureScenarioRecordModalDom() {
  if (document.getElementById('ssqScenarioRecordModal')) return;

  const styleEl = document.createElement('style');
  styleEl.id = 'ssqScenarioRecordModalStyles';
  styleEl.textContent = `
    #ssqScenarioRecordModal .srec-shell {
      width: min(1040px, 94vw);
      height: min(650px, 86vh);
      background: #131720;
      border: 1px solid #283142;
      border-radius: 12px;
      display: flex;
      flex-direction: column;
      overflow: hidden;
      box-shadow: 0 28px 70px rgba(0, 0, 0, 0.72);
    }
    #ssqScenarioRecordModal .srec-head {
      padding: 13px 18px;
      background: #161b26;
      border-bottom: 1px solid #242c3c;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-shrink: 0;
    }
    #ssqScenarioRecordModal .srec-body {
      flex: 1;
      min-height: 0;
      display: grid;
      grid-template-columns: 340px minmax(0, 1fr);
    }
    #ssqScenarioRecordModal .srec-left {
      background: #10141c;
      border-right: 1px solid #232b3a;
      display: flex;
      flex-direction: column;
      min-height: 0;
    }
    #ssqScenarioRecordModal .srec-tabs {
      display: flex;
      gap: 5px;
      padding: 10px 12px;
      border-bottom: 1px solid #1f2634;
      flex-shrink: 0;
      flex-wrap: wrap;
    }
    #ssqScenarioRecordModal .srec-tab {
      background: #171c27;
      border: 1px solid #262f40;
      color: #94a3b8;
      font-size: 11.5px;
      font-weight: 700;
      padding: 5px 10px;
      border-radius: 6px;
      cursor: pointer;
      transition: 0.15s;
    }
    #ssqScenarioRecordModal .srec-tab:hover {
      color: #e2e8f0;
      border-color: #38465e;
    }
    #ssqScenarioRecordModal .srec-tab.active {
      background: rgba(59, 130, 246, 0.18);
      border-color: rgba(96, 165, 250, 0.55);
      color: #93c5fd;
    }
    #ssqScenarioRecordModal .srec-list {
      flex: 1;
      overflow-y: auto;
      padding: 8px 10px;
      display: flex;
      flex-direction: column;
      gap: 4px;
    }
    #ssqScenarioRecordModal .srec-url-group {
      font-size: 11px;
      font-weight: 700;
      color: #64748b;
      padding: 6px 6px 3px 6px;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    #ssqScenarioRecordModal .srec-row {
      padding: 9px 10px;
      border-radius: 8px;
      border: 1px solid transparent;
      background: transparent;
      cursor: pointer;
      display: flex;
      align-items: flex-start;
      gap: 9px;
      transition: 0.12s;
    }
    #ssqScenarioRecordModal .srec-row:hover {
      background: #171d29;
      border-color: #252f42;
    }
    #ssqScenarioRecordModal .srec-row.selected {
      background: rgba(37, 99, 235, 0.16);
      border-color: rgba(96, 165, 250, 0.48);
    }
    #ssqScenarioRecordModal .srec-pager {
      padding: 9px 12px;
      border-top: 1px solid #1f2634;
      background: #121721;
      display: flex;
      align-items: center;
      gap: 12px;
      font-size: 11.5px;
      color: #94a3b8;
      flex-shrink: 0;
    }
    #ssqScenarioRecordModal .srec-pager button {
      background: transparent;
      border: none;
      color: #cbd5e1;
      font-size: 11.5px;
      font-weight: 700;
      cursor: pointer;
      padding: 3px 6px;
      border-radius: 5px;
    }
    #ssqScenarioRecordModal .srec-pager button:disabled {
      opacity: 0.35;
      cursor: default;
    }
    #ssqScenarioRecordModal .srec-right {
      padding: 20px 24px;
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      gap: 16px;
      min-height: 0;
      background: #131720;
    }
    #ssqScenarioRecordModal .srec-preview-box {
      border: 1px dashed #2b3548;
      background: #0d1118;
      border-radius: 9px;
      min-height: 150px;
      max-height: 290px;
      overflow: hidden;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      color: #64748b;
      font-size: 12.5px;
      position: relative;
    }
    #ssqScenarioRecordModal .srec-preview-box img {
      max-width: 100%;
      max-height: 270px;
      object-fit: contain;
      cursor: zoom-in;
    }
    #ssqScenarioRecordModal .srec-kv {
      display: grid;
      grid-template-columns: 92px minmax(0, 1fr);
      row-gap: 10px;
      column-gap: 14px;
      font-size: 12.5px;
      padding-top: 4px;
    }
    #ssqScenarioRecordModal .srec-kv-k {
      color: #64748b;
      font-weight: 600;
    }
    #ssqScenarioRecordModal .srec-kv-v {
      color: #e2e8f0;
      font-weight: 600;
      word-break: break-all;
    }
  `;
  document.head.appendChild(styleEl);

  const wrap = document.createElement('div');
  wrap.id = 'ssqScenarioRecordModal';
  wrap.className = 'modal-backdrop';
  wrap.style.cssText = 'display:none; z-index:9650;';
  wrap.onclick = (e) => {
    if (e.target === wrap) closeScenarioRecordModal();
  };
  wrap.innerHTML = `
    <div class="srec-shell">
      <div class="srec-head">
        <div style="display:flex; align-items:center; gap:11px; min-width:0;">
          <div style="width:32px; height:32px; border-radius:8px; background:#2563eb; color:#fff; display:flex; align-items:center; justify-content:center; font-size:14px; flex-shrink:0;">
            <i class="fa-solid fa-list-check"></i>
          </div>
          <div style="min-width:0;">
            <div style="font-size:14.5px; font-weight:800; color:#f8fafc;" id="srecHeaderCount">레코드 0개</div>
            <div style="font-size:11.5px; color:#94a3b8; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;" id="srecHeaderSub">-</div>
          </div>
        </div>
        <button type="button" class="tb-icon-btn" style="font-size:15px; padding:5px 9px;" onclick="closeScenarioRecordModal()" title="닫기 (ESC)">
          <i class="fa-solid fa-xmark"></i>
        </button>
      </div>

      <div class="srec-body" id="srecBodyGrid">
        <div class="srec-left">
          <div class="srec-tabs" id="srecTabsBar"></div>
          <div class="srec-list" id="srecStepList"></div>
          <div class="srec-pager" id="srecPagerBar"></div>
        </div>
        <div class="srec-right" id="srecDetailPane"></div>
      </div>
    </div>
  `;
  document.body.appendChild(wrap);

  document.addEventListener('keydown', (e) => {
    if (!SREC_MODAL_STATE.open) return;
    if (e.key === 'Escape') {
      closeScenarioRecordModal();
    } else if (SREC_MODAL_STATE.tab !== 'logs' && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
      const tag = (document.activeElement?.tagName || '').toLowerCase();
      if (tag === 'input' || tag === 'textarea') return;
      e.preventDefault();
      stepScenarioRecordNav(e.key === 'ArrowDown' ? 1 : -1);
    }
  });
}

function buildScenarioInspectionSteps(scn) {
  let urls = [];
  let title = '빠른 URL 검증';
  let checks = {
    link_group: true, anchor: true, external_download: true, cta_landing: true,
    video_play: true, visual_group: true, overlap: true, broken_image: true,
    blank_area: true, overflow: true, duplicated: true, pfs_filter: true,
  };
  let deviceLabel = 'Chrome 1440×900 (PC)';
  let prioLabel = '보통 (P2)';
  let scnBugs = [];
  let hasRun = false;

  if (scn && !WS_STATE.quickUrlMode) {
    urls = (scn.urls || []).filter(Boolean);
    title = scn.name || '시나리오';
    checks = { ...checks, ...(scn.checks || {}) };
    deviceLabel = scn.device === 'mobile' ? 'Chrome Mobile 390×844' : (scn.device === 'both' ? 'PC + Mobile 동시 검증' : 'Chrome 1280×720');
    const pMap = { P0: '긴급 (P0)', P1: '높음 (P1)', P2: '보통 (P2)', P3: '낮음 (P3)' };
    prioLabel = pMap[scn.priority] || `${scn.priority || 'P2'}`;
    scnBugs = (WS_STATE.bugs || []).filter(b => b.scenario_id === scn.id && b.status !== 'closed');
    hasRun = Number(scn.run_count || 0) > 0 || !!scn.last_run || scnBugs.length > 0;
  } else {
    const rawTxt = (document.getElementById('urlInput')?.value || '').trim();
    urls = rawTxt.split(/\r?\n/).map(s => s.trim()).filter(s => s.startsWith('http'));
    if (urls.length === 0) urls = ['https://www.samsung.com/'];
  }

  const steps = [];
  urls.forEach((url) => {
    const cleanHostPath = url.replace(/^https?:\/\//i, '').replace(/\/$/, '');
    const urlBugs = scnBugs.filter(b => !b.page_url || b.page_url === url || url.includes(b.page_url) || b.page_url.includes(url));
    const sampleShotBug = urlBugs.find(b => (b.page_screenshot && !String(b.page_screenshot).startsWith('HTML_')) || (b.img_src && !String(b.img_src).startsWith('HTML_')));
    const sampleImg = sampleShotBug ? (sampleShotBug.page_screenshot || sampleShotBug.img_src || '') : '';

    // 1. Action: Navigate & Render
    steps.push({
      kind: 'action',
      kindBadge: '네비게이트',
      urlGroup: cleanHostPath,
      url,
      shortTitle: `URL로 이동합니다 ${url}`,
      subLabel: '네비게이트',
      fullTitle: `URL로 이동합니다 ${url}`,
      desc: '대상 삼성닷컴 페이지에 접속하여 쿠키 배너·지역 팝업을 제어하고 전체 스크롤 지연 로딩(Lazy-load) 리소스를 활성화합니다.',
      deviceLabel,
      importance: '낮음 (Low)',
      screenshot: sampleImg,
      matchedBugs: [],
      hasRun,
    });

    // 2. Verify: Visual / Layout / Image / Overlap / Duplicate
    if (checks.visual_group || checks.broken_image || checks.blank_area || checks.overlap || checks.overflow || checks.duplicated) {
      const vBugs = urlBugs.filter(b => /이미지|겹침|가독성|중복|공백/.test(b.bug_kind || ''));
      const vShot = vBugs.find(b => b.img_src && !String(b.img_src).startsWith('HTML_'));
      const activeRules = [];
      if (checks.broken_image || checks.blank_area) activeRules.push('깨진·빈 이미지');
      if (checks.overlap || checks.overflow) activeRules.push('텍스트 겹침·잘림');
      if (checks.duplicated) activeRules.push('콘텐츠 중복 노출');

      steps.push({
        kind: 'verify',
        kindBadge: '페이지 표시 상태 검사',
        urlGroup: cleanHostPath,
        url,
        shortTitle: '페이지 디자인 전수 검사 (실행 시 현재 페이지 기준 재검사)',
        subLabel: '페이지 표시 상태 검사',
        fullTitle: '페이지 디자인 전수 검사 (실행 시 현재 페이지 기준 재검사)',
        desc: `활성 세부 규칙: ${activeRules.join(' · ') || '화면 레이아웃 전반'} 및 7대 페이지 타입(PD·MKTPD·PCD·Explore·Home·Offer) 타이틀/카드 균일성을 점검합니다.`,
        deviceLabel,
        importance: prioLabel,
        screenshot: vShot ? vShot.img_src : sampleImg,
        matchedBugs: vBugs,
        hasRun,
      });
    }

    // 3. Verify: Links / CTA / Anchor
    if (checks.link_group || checks.cta_landing || checks.anchor || checks.external_download) {
      const lBugs = urlBugs.filter(b => /링크|CTA/.test(b.bug_kind || ''));
      steps.push({
        kind: 'verify',
        kindBadge: '링크 · CTA 응답 검사',
        urlGroup: cleanHostPath,
        url,
        shortTitle: '하위 링크 · 구매 CTA 랜딩 및 리다이렉트 정합성 검사',
        subLabel: '링크 · 네트워크 응답 검사',
        fullTitle: '하위 링크 · 구매 CTA 랜딩 및 리다이렉트 정합성 검사',
        desc: '본문 내 모든 버튼·배너 링크의 404 에러, 국가코드 이탈 리다이렉트, 빈 구매 CTA 및 상단 앵커 스크롤 이동을 전수 점검합니다.',
        deviceLabel,
        importance: prioLabel,
        screenshot: '',
        matchedBugs: lBugs,
        hasRun,
      });
    }

    // 4. Verify: Video & Carousel Media
    if (checks.video_play) {
      const mBugs = urlBugs.filter(b => /동영상|비디오/.test(b.bug_kind || ''));
      const mShot = mBugs.find(b => b.img_src && !String(b.img_src).startsWith('HTML_'));
      steps.push({
        kind: 'verify',
        kindBadge: '미디어 · 비디오 검사',
        urlGroup: cleanHostPath,
        url,
        shortTitle: '동영상 · 팝업 비디오 및 인터랙티브 모션 재생 검사',
        subLabel: '미디어 재생 상태 검사',
        fullTitle: '동영상 · 팝업 비디오 및 인터랙티브 모션 재생 검사',
        desc: '인라인 비디오 소스 누락, 패럴랙스 스크롤 비디오 정지 결함 및 모달 팝업 플레이어 정상 구동 여부를 점검합니다.',
        deviceLabel,
        importance: prioLabel,
        screenshot: mShot ? mShot.img_src : '',
        matchedBugs: mBugs,
        hasRun,
      });
    }

    // 5. Verify: Stage 2 PFS Filter Audit (only when URL looks like PFS/listing or pfs defects exist)
    const pfsBugs = urlBugs.filter(b => /필터|PFS/i.test(b.bug_kind || ''));
    if (checks.pfs_filter && (pfsBugs.length > 0 || /\/(smartphones|tvs|refrigerators|washers|monitors|tablets|computers|watches|audio-sound)\/all-/i.test(url))) {
      steps.push({
        kind: 'verify',
        kindBadge: 'PFS 필터 · 스펙 감사',
        urlGroup: cleanHostPath,
        url,
        shortTitle: 'PFS 제품군 필터 조합 · 노출 건수 · 스펙 정합성 감사',
        subLabel: 'Stage 2 필터 매트릭스 검사',
        fullTitle: 'PFS 제품군 필터 조합 · 노출 건수 · 스펙 정합성 감사',
        desc: '다중 필터 선택 시 0건 오류, 결과 카운트 불일치 및 제품 카드 스펙 데이터 누락 여부를 교차 검증합니다.',
        deviceLabel,
        importance: prioLabel,
        screenshot: '',
        matchedBugs: pfsBugs,
        hasRun,
      });
    }
  });

  return { title, steps };
}

function getFilteredScenarioRecordSteps() {
  const all = SREC_MODAL_STATE.steps || [];
  if (SREC_MODAL_STATE.tab === 'action') return all.filter(s => s.kind === 'action');
  if (SREC_MODAL_STATE.tab === 'verify') return all.filter(s => s.kind === 'verify');
  return all;
}

function openScenarioRecordModal(initialTab = 'all') {
  ensureScenarioRecordModalDom();
  const scn = getActiveScenarioObj();
  const built = buildScenarioInspectionSteps(scn);
  SREC_MODAL_STATE.steps = built.steps;
  SREC_MODAL_STATE.scnTitle = built.title;
  SREC_MODAL_STATE.tab = initialTab || 'all';
  SREC_MODAL_STATE.selectedIdx = 0;
  SREC_MODAL_STATE.open = true;

  const modal = document.getElementById('ssqScenarioRecordModal');
  if (modal) modal.style.display = 'flex';

  renderScenarioRecordModal();
  refreshScenarioRecordLiveLogs();

  if (SREC_MODAL_STATE.pollTimer) clearInterval(SREC_MODAL_STATE.pollTimer);
  SREC_MODAL_STATE.pollTimer = setInterval(() => {
    if (!SREC_MODAL_STATE.open) {
      clearInterval(SREC_MODAL_STATE.pollTimer);
      SREC_MODAL_STATE.pollTimer = null;
      return;
    }
    refreshScenarioRecordLiveLogs();
  }, 1500);
}

function closeScenarioRecordModal() {
  SREC_MODAL_STATE.open = false;
  if (SREC_MODAL_STATE.pollTimer) {
    clearInterval(SREC_MODAL_STATE.pollTimer);
    SREC_MODAL_STATE.pollTimer = null;
  }
  const modal = document.getElementById('ssqScenarioRecordModal');
  if (modal) modal.style.display = 'none';
}

function setScenarioRecordTab(tab) {
  SREC_MODAL_STATE.tab = tab;
  SREC_MODAL_STATE.selectedIdx = 0;
  renderScenarioRecordModal();
}

function selectScenarioRecordStep(idx) {
  SREC_MODAL_STATE.selectedIdx = idx;
  const listEl = document.getElementById('srecStepList');
  const savedScroll = listEl ? listEl.scrollTop : 0;
  renderScenarioRecordModal();
  const nextListEl = document.getElementById('srecStepList');
  if (nextListEl) nextListEl.scrollTop = savedScroll;
}

function stepScenarioRecordNav(delta) {
  const list = getFilteredScenarioRecordSteps();
  if (list.length === 0) return;
  const next = Math.max(0, Math.min(list.length - 1, SREC_MODAL_STATE.selectedIdx + delta));
  SREC_MODAL_STATE.selectedIdx = next;
  renderScenarioRecordModal();
  const activeRow = document.querySelector('#srecStepList .srec-row.selected');
  if (activeRow) activeRow.scrollIntoView({ block: 'nearest' });
}

function refreshScenarioRecordLiveLogs() {
  fetch('/api/status')
    .then(r => r.json())
    .then(st => {
      if (!st) return;
      SREC_MODAL_STATE.statusInfo = {
        status: st.status || 'idle',
        progress: Number(st.progress || 0),
        current_stage: st.current_stage || '대기 중',
      };
      if (Array.isArray(st.logs) && st.logs.length > 0) {
        SREC_MODAL_STATE.logsCache = st.logs.slice();
      }
      if (SREC_MODAL_STATE.open && SREC_MODAL_STATE.tab === 'logs') {
        renderScenarioRecordLogsPane();
      }
    })
    .catch(() => {});
}

function renderScenarioRecordLogsPane() {
  const rightEl = document.getElementById('srecDetailPane');
  if (!rightEl) return;
  const st = SREC_MODAL_STATE.statusInfo || {};
  const lines = SREC_MODAL_STATE.logsCache.length > 0
    ? SREC_MODAL_STATE.logsCache
    : (document.getElementById('consoleLogs')?.innerText ? document.getElementById('consoleLogs').innerText.split('\n') : []);
  const qEl = document.getElementById('srecLogSearchInput');
  const q = (qEl ? qEl.value : '').trim().toLowerCase();
  const filtered = q ? lines.filter(l => String(l).toLowerCase().includes(q)) : lines;

  let stPill = `<span class="exec-stat-pill">● 대기 중</span>`;
  if (st.status === 'running') stPill = `<span class="exec-stat-pill" style="border-color:rgba(56,189,248,0.45); color:#bae6fd;">● 실행 중 (${st.progress || 0}%)</span>`;
  else if (st.status === 'completed') stPill = `<span class="exec-stat-pill" style="border-color:rgba(52,179,104,0.45); color:#86efac;">● 최근 실행 완료</span>`;

  if (!document.getElementById('srecTerminalPre')) {
    rightEl.innerHTML = `
      <div style="display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap;">
        <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
          <span style="font-size:14px; font-weight:800; color:#f8fafc;"><i class="fa-solid fa-terminal" style="color:#38bdf8; margin-right:6px;"></i>실시간 실행 터미널 로그</span>
          <span id="srecLogStatusMount">${stPill}</span>
          <span id="srecLogLineCnt" style="font-size:11px; color:#64748b; font-family:Consolas,monospace;">${lines.length}줄</span>
        </div>
        <div style="display:flex; align-items:center; gap:6px;">
          <input type="text" id="srecLogSearchInput" oninput="renderScenarioRecordLogsPane()" placeholder="🔍 키워드 필터 (ERROR, URL...)" style="width:190px; padding:4px 9px; font-size:11.5px; border-radius:6px; background:#0d1118; border:1px solid #263042; color:#e2e8f0;">
          <button type="button" class="ws-btn" style="padding:4px 9px; font-size:11px;" onclick="navigator.clipboard?.writeText(document.getElementById('srecTerminalPre')?.innerText||'').then(()=>showToast('터미널 로그가 복사되었습니다.','success'))"><i class="fa-regular fa-copy"></i> 복사</button>
          <button type="button" class="ws-btn" style="padding:4px 9px; font-size:11px;" onclick="SREC_MODAL_STATE.logsCache=[]; clearLogs(); renderScenarioRecordLogsPane();"><i class="fa-regular fa-trash-can"></i> 비우기</button>
        </div>
      </div>
      <div id="srecLogStageTxt" style="font-size:11.5px; color:#93c5fd;">현재 단계: ${escapeHtml(st.current_stage || '대기 중')}</div>
      <pre id="srecTerminalPre" style="flex:1; min-height:0; margin:0; background:#080b11; border:1px solid #1e2636; border-radius:8px; padding:13px 15px; font-family:Consolas,'Malgun Gothic',monospace; font-size:12px; line-height:1.65; color:#d1d5db; overflow-y:auto; white-space:pre-wrap; word-break:break-all;"></pre>
    `;
  } else {
    const sm = document.getElementById('srecLogStatusMount');
    const cm = document.getElementById('srecLogLineCnt');
    const stg = document.getElementById('srecLogStageTxt');
    if (sm) sm.innerHTML = stPill;
    if (cm) cm.innerText = q ? `${filtered.length} / ${lines.length}줄` : `${lines.length}줄`;
    if (stg) stg.innerText = `현재 단계: ${st.current_stage || '대기 중'}`;
  }

  const pre = document.getElementById('srecTerminalPre');
  if (pre) {
    pre.innerText = filtered.length > 0
      ? filtered.join('\n')
      : (q ? `'${q}' 일치 로그가 없습니다.` : '시스템 준비 완료. 시나리오 [실행] 시 실시간 엔진 로그가 이곳에 기록됩니다.');
    pre.scrollTop = pre.scrollHeight;
  }
}

function renderScenarioRecordModal() {
  const allSteps = SREC_MODAL_STATE.steps || [];
  const actionCnt = allSteps.filter(s => s.kind === 'action').length;
  const verifyCnt = allSteps.filter(s => s.kind === 'verify').length;

  const hdrCnt = document.getElementById('srecHeaderCount');
  const hdrSub = document.getElementById('srecHeaderSub');
  if (hdrCnt) hdrCnt.innerText = `레코드 ${allSteps.length}개`;
  if (hdrSub) hdrSub.innerText = SREC_MODAL_STATE.scnTitle || '-';

  const tabsEl = document.getElementById('srecTabsBar');
  if (tabsEl) {
    const t = SREC_MODAL_STATE.tab;
    tabsEl.innerHTML = `
      <button type="button" class="srec-tab ${t === 'all' ? 'active' : ''}" onclick="setScenarioRecordTab('all')">전체 ${allSteps.length}</button>
      <button type="button" class="srec-tab ${t === 'action' ? 'active' : ''}" onclick="setScenarioRecordTab('action')">동작 ${actionCnt}</button>
      <button type="button" class="srec-tab ${t === 'verify' ? 'active' : ''}" onclick="setScenarioRecordTab('verify')">검증 ${verifyCnt}</button>
      <button type="button" class="srec-tab ${t === 'logs' ? 'active' : ''}" onclick="setScenarioRecordTab('logs')"><i class="fa-solid fa-terminal" style="font-size:10px; margin-right:3px;"></i>실행 로그</button>
    `;
  }

  const listEl = document.getElementById('srecStepList');
  const pagerEl = document.getElementById('srecPagerBar');
  const rightEl = document.getElementById('srecDetailPane');
  if (!listEl || !pagerEl || !rightEl) return;

  const visible = getFilteredScenarioRecordSteps();
  if (SREC_MODAL_STATE.selectedIdx >= visible.length) SREC_MODAL_STATE.selectedIdx = 0;

  // Render Left Step List grouped by URL
  let lastGroup = '';
  let listHtml = '';
  visible.forEach((st, idx) => {
    if (st.urlGroup !== lastGroup) {
      lastGroup = st.urlGroup;
      listHtml += `<div class="srec-url-group" title="${escapeHtml(st.url)}">${escapeHtml(st.urlGroup)}</div>`;
    }
    const isSel = SREC_MODAL_STATE.tab !== 'logs' && idx === SREC_MODAL_STATE.selectedIdx;
    const iconHtml = st.kind === 'action'
      ? `<span style="color:#60a5fa; font-size:12px; width:18px; text-align:center; margin-top:2px;"><i class="fa-solid fa-arrow-right"></i></span>`
      : `<span style="color:#94a3b8; font-size:12px; width:18px; text-align:center; margin-top:2px;"><i class="fa-solid fa-expand"></i></span>`;
    const bugBadge = (st.kind === 'verify' && st.matchedBugs && st.matchedBugs.length > 0)
      ? `<span style="color:#f87171; font-size:10px; font-weight:800; margin-left:4px;">● ${st.matchedBugs.length}</span>`
      : '';

    listHtml += `
      <div class="srec-row ${isSel ? 'selected' : ''}" onclick="if(SREC_MODAL_STATE.tab==='logs') SREC_MODAL_STATE.tab='all'; selectScenarioRecordStep(${idx});">
        <span style="font-size:11px; color:#64748b; font-family:Consolas,monospace; min-width:14px; margin-top:2px;">${idx + 1}</span>
        ${iconHtml}
        <div style="min-width:0; flex:1;">
          <div style="font-size:12px; font-weight:700; color:#e2e8f0; line-height:1.38; display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden;">
            ${escapeHtml(st.shortTitle)}${bugBadge}
          </div>
          <div style="font-size:10.5px; color:#64748b; margin-top:2px;">${escapeHtml(st.subLabel)}</div>
        </div>
      </div>
    `;
  });
  listEl.innerHTML = listHtml || `<div style="padding:20px; text-align:center; font-size:12px; color:#64748b;">표시할 스텝이 없습니다.</div>`;

  const totalVis = visible.length;
  const curIdx = SREC_MODAL_STATE.selectedIdx;
  pagerEl.innerHTML = `
    <button type="button" ${curIdx <= 0 || SREC_MODAL_STATE.tab === 'logs' ? 'disabled' : ''} onclick="stepScenarioRecordNav(-1)"><i class="fa-solid fa-chevron-up" style="font-size:10px; margin-right:3px;"></i>이전</button>
    <button type="button" ${curIdx >= totalVis - 1 || SREC_MODAL_STATE.tab === 'logs' ? 'disabled' : ''} onclick="stepScenarioRecordNav(1)"><i class="fa-solid fa-chevron-down" style="font-size:10px; margin-right:3px;"></i>다음</button>
    <span style="font-family:Consolas,monospace; font-size:11px; color:#64748b;">${totalVis > 0 ? `${curIdx + 1} / ${totalVis}` : '0 / 0'}</span>
  `;

  if (SREC_MODAL_STATE.tab === 'logs') {
    rightEl.innerHTML = '';
    renderScenarioRecordLogsPane();
    return;
  }

  const active = visible[curIdx];
  if (!active) {
    rightEl.innerHTML = `<div style="color:#64748b; font-size:12.5px;">선택된 스텝이 없습니다.</div>`;
    return;
  }

  const previewHtml = active.screenshot
    ? `
      <div class="srec-preview-box" onclick="openTriageImagePreviewModal('${escapeHtml(active.screenshot)}', '${escapeHtml(active.fullTitle)}')">
        <span class="triage-evidence-tag"><i class="fa-solid fa-camera"></i> 저장된 실행 캡처 화면 (클릭하여 확대)</span>
        <img src="${escapeHtml(active.screenshot)}" alt="Step Screenshot" onerror="this.parentElement.innerHTML='<div style=\\'padding:26px;\\'><i class=\\'fa-regular fa-eye-slash\\' style=\\'margin-right:6px;\\'></i>저장된 화면이 없습니다</div>';">
      </div>
    `
    : `
      <div class="srec-preview-box" style="min-height:92px;">
        <div><i class="fa-regular fa-eye-slash" style="margin-right:6px;"></i>저장된 화면이 없습니다</div>
      </div>
    `;

  let statusHtml = `<span style="color:#94a3b8;">실행 전 (대기)</span>`;
  if (active.kind === 'action' && active.hasRun) {
    statusHtml = `<span style="color:#34b368;">✔ 페이지 접속 완료</span>`;
  } else if (active.kind === 'verify' && active.matchedBugs && active.matchedBugs.length > 0) {
    statusHtml = `<span style="color:#f87171;">● 검출 이슈 ${active.matchedBugs.length}건 확인됨</span>`;
  } else if (active.kind === 'verify' && active.hasRun) {
    statusHtml = `<span style="color:#34b368;">✔ 이상 없음 (통과)</span>`;
  }

  const bugsSummaryHtml = (active.matchedBugs && active.matchedBugs.length > 0)
    ? `
      <div style="margin-top:4px; background:#0f131c; border:1px solid #242d3f; border-radius:8px; padding:11px 13px; display:flex; flex-direction:column; gap:6px;">
        <div style="font-size:11.5px; font-weight:800; color:#fca5a5;">이 단계에서 검출된 이슈 (${active.matchedBugs.length}건)</div>
        ${active.matchedBugs.slice(0, 5).map(b => {
          const inf = wsBugHumanInfo(b);
          return `
            <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; font-size:12px; padding:5px 8px; background:#151a25; border-radius:6px; cursor:pointer;" onclick="closeScenarioRecordModal(); selectTriageInspectorBug('scn', '${escapeHtml(b.bug_id)}');">
              <span style="color:#e2e8f0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;"><strong style="color:#93c5fd; font-family:Consolas,monospace; margin-right:6px;">${escapeHtml(b.bug_id)}</strong>${escapeHtml(inf.headline)}</span>
              <span style="font-size:11px; color:#60a5fa; white-space:nowrap;">인스펙터 보기 →</span>
            </div>
          `;
        }).join('')}
      </div>
    `
    : '';

  rightEl.innerHTML = `
    <div>
      <span class="scn-meta-pill" style="padding:3px 9px; font-size:11px; color:#cbd5e1; margin-bottom:10px; display:inline-block;">${escapeHtml(active.kindBadge)}</span>
      <div style="font-size:16px; font-weight:800; color:#f8fafc; line-height:1.4; word-break:break-all;">
        ${curIdx + 1}. ${escapeHtml(active.fullTitle)}
      </div>
      <div style="font-size:12px; color:#94a3b8; margin-top:6px; line-height:1.5;">
        ${escapeHtml(active.desc)}
      </div>
    </div>

    ${previewHtml}

    <div class="srec-kv">
      <div class="srec-kv-k">페이지</div>
      <div class="srec-kv-v"><a href="${escapeHtml(active.url)}" target="_blank" style="color:#93c5fd; text-decoration:none;">${escapeHtml(active.url)}</a></div>
      <div class="srec-kv-k">실행 환경</div>
      <div class="srec-kv-v">${escapeHtml(active.deviceLabel)}</div>
      <div class="srec-kv-k">중요도</div>
      <div class="srec-kv-v">${escapeHtml(active.importance)}</div>
      <div class="srec-kv-k">최근 상태</div>
      <div class="srec-kv-v">${statusHtml}</div>
    </div>

    ${bugsSummaryHtml}
  `;
}

// Ensure both legacy buttons (toggleConsoleDrawer in scenario header) and new openConsoleLogModal open the Scenario Record & Log Modal
window.openConsoleLogModal = function(mode) {
  openScenarioRecordModal(mode === 'logs' ? 'logs' : 'all');
};

function upgradeScenarioLogButtonsToModal() {
  ensureScenarioRecordModalDom();
  const btns = document.querySelectorAll('#wsScenarioDetailWrap button[onclick*="toggleConsoleDrawer"], #wsScenarioDetailWrap button[onclick*="openConsoleLogModal"], #qaInputCard button[onclick*="toggleConsoleDrawer"], #qaInputCard button[onclick*="openConsoleLogModal"]');
  btns.forEach(btn => {
    btn.setAttribute('onclick', "openScenarioRecordModal('all')");
    btn.innerHTML = '<i class="fa-regular fa-eye"></i> 레코드 보기';
    btn.title = '시나리오 검증 스텝 레코드 및 실행 로그 팝업 보기';
  });
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', upgradeScenarioLogButtonsToModal);
} else {
  upgradeScenarioLogButtonsToModal();
}

// ==========================================================================
// 11. High-Speed Triage Keyboard Shortcuts & 1-Click PC/MO/Both Switcher
// ==========================================================================
function ensureWorkbenchPowerFeaturesDom() {
  if (!document.getElementById('ssqPowerFeaturesStyles')) {
    const st = document.createElement('style');
    st.id = 'ssqPowerFeaturesStyles';
    st.textContent = `
      .triage-kbd {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        min-width: 17px;
        height: 16px;
        padding: 0 4px;
        margin-left: 3px;
        font-family: Consolas, 'Segoe UI', monospace;
        font-size: 10px;
        font-weight: 800;
        line-height: 1;
        color: #cbd5e1;
        background: rgba(15, 23, 42, 0.72);
        border: 1px solid rgba(148, 163, 184, 0.32);
        border-radius: 4px;
        box-shadow: inset 0 -1px 0 rgba(0,0,0,0.45);
      }
      .triage-hotkey-strip {
        display: flex;
        align-items: center;
        gap: 10px;
        flex-wrap: wrap;
        padding: 6px 10px;
        background: #10141d;
        border: 1px solid #202838;
        border-radius: 7px;
        font-size: 11px;
        color: #94a3b8;
      }
      .triage-hotkey-strip .hk-chip {
        display: inline-flex;
        align-items: center;
        gap: 3px;
        color: #cbd5e1;
      }
      .scn-quick-dev-seg {
        display: inline-flex;
        align-items: center;
        background: #12161f;
        border: 1px solid #283142;
        border-radius: 7px;
        padding: 2px;
        gap: 2px;
      }
      .scn-quick-dev-btn {
        background: transparent;
        border: 1px solid transparent;
        color: #94a3b8;
        font-size: 11.5px;
        font-weight: 700;
        padding: 4px 8px;
        border-radius: 5px;
        cursor: pointer;
        display: inline-flex;
        align-items: center;
        gap: 4px;
        transition: 0.14s;
        white-space: nowrap;
      }
      .scn-quick-dev-btn:hover {
        color: #f1f5f9;
        background: rgba(255, 255, 255, 0.04);
      }
      .scn-quick-dev-btn.active {
        background: rgba(37, 99, 235, 0.22);
        border-color: rgba(96, 165, 250, 0.52);
        color: #93c5fd;
      }
      .scn-quick-dev-btn.dev-both.active {
        background: rgba(16, 185, 129, 0.18);
        border-color: rgba(52, 211, 153, 0.5);
        color: #6ee7b7;
      }
      .omni-dev-seg {
        display: inline-flex;
        align-items: center;
        background: #0f141e;
        border: 1px solid #263044;
        border-radius: 5px;
        padding: 1px;
        gap: 1px;
        flex-shrink: 0;
      }
      .omni-dev-btn {
        background: transparent;
        border: none;
        color: #64748b;
        font-size: 10.5px;
        font-weight: 800;
        padding: 3px 6px;
        border-radius: 4px;
        cursor: pointer;
        transition: 0.12s;
      }
      .omni-dev-btn:hover {
        color: #cbd5e1;
      }
      .omni-dev-btn.active {
        background: rgba(59, 130, 246, 0.24);
        color: #93c5fd;
      }
      .dev-pill {
        display: inline-flex;
        align-items: center;
        gap: 3px;
        padding: 1px 5px;
        border-radius: 4px;
        font-size: 9.5px;
        font-weight: 800;
        line-height: 1.25;
        letter-spacing: 0.2px;
        white-space: nowrap;
      }
      .dev-pill.dev-pc {
        background: rgba(59, 130, 246, 0.14);
        border: 1px solid rgba(96, 165, 250, 0.36);
        color: #93c5fd;
      }
      .dev-pill.dev-mo {
        background: rgba(168, 85, 247, 0.2);
        border: 1px solid rgba(192, 132, 252, 0.5);
        color: #e9d5ff;
      }
    `;
    document.head.appendChild(st);
  }

  // 1. Mount 1-click PC / MO / 동시 switcher right next to Scenario [▶ 실행] button (#btnScnRunHero)
  const runHeroBtn = document.getElementById('btnScnRunHero');
  if (runHeroBtn && runHeroBtn.parentElement && !document.getElementById('wsScnQuickDeviceSeg')) {
    const seg = document.createElement('div');
    seg.id = 'wsScnQuickDeviceSeg';
    seg.className = 'scn-quick-dev-seg';
    seg.title = '설정 창을 열지 않고 실행 디바이스 프리셋을 즉시 전환합니다';
    seg.innerHTML = `
      <button type="button" class="scn-quick-dev-btn active" data-dev="desktop" onclick="quickSwitchActiveScenarioDevice('desktop')" title="Desktop (PC 1440×900) 단독 검증">
        <i class="fa-solid fa-desktop" style="font-size:10px;"></i><span>PC</span>
      </button>
      <button type="button" class="scn-quick-dev-btn" data-dev="mobile" onclick="quickSwitchActiveScenarioDevice('mobile')" title="Mobile (390×844 반응형) 단독 검증">
        <i class="fa-solid fa-mobile-screen" style="font-size:10px;"></i><span>MO</span>
      </button>
      <button type="button" class="scn-quick-dev-btn dev-both" data-dev="both" onclick="quickSwitchActiveScenarioDevice('both')" title="PC + Mobile 동시 교차 검증">
        <i class="fa-solid fa-bolt" style="font-size:10px;"></i><span>동시</span>
      </button>
    `;
    runHeroBtn.parentElement.insertBefore(seg, runHeroBtn);
  }

  // 2. Mount compact [PC | MO | 동시] switcher inside Top Command Omnibox right before [즉시 검증]
  const omniRunBtn = document.querySelector('.wb-url-omnibox .wb-omni-run-btn');
  if (omniRunBtn && omniRunBtn.parentElement && !document.getElementById('cmdQuickDeviceSeg')) {
    const oSeg = document.createElement('div');
    oSeg.id = 'cmdQuickDeviceSeg';
    oSeg.className = 'omni-dev-seg';
    oSeg.title = '즉시 검증 실행 시 적용할 디바이스 프리셋';
    oSeg.innerHTML = `
      <button type="button" class="omni-dev-btn active" data-dev="desktop" onclick="setQuickOmniDevice('desktop')">PC</button>
      <button type="button" class="omni-dev-btn" data-dev="mobile" onclick="setQuickOmniDevice('mobile')">MO</button>
      <button type="button" class="omni-dev-btn" data-dev="both" onclick="setQuickOmniDevice('both')">동시</button>
    `;
    omniRunBtn.parentElement.insertBefore(oSeg, omniRunBtn);
  }

  const activeScn = getActiveScenarioObj();
  syncQuickDeviceSwitchersUI((activeScn && activeScn.device) || (typeof config !== 'undefined' ? config.device : 'desktop'));
}

function syncQuickDeviceSwitchersUI(dev) {
  const norm = (dev === 'mobile' || dev === 'both') ? dev : 'desktop';
  const scnSeg = document.getElementById('wsScnQuickDeviceSeg');
  if (scnSeg) {
    scnSeg.querySelectorAll('.scn-quick-dev-btn').forEach(btn => {
      btn.classList.toggle('active', btn.getAttribute('data-dev') === norm);
    });
  }
  const omniSeg = document.getElementById('cmdQuickDeviceSeg');
  if (omniSeg) {
    omniSeg.querySelectorAll('.omni-dev-btn').forEach(btn => {
      btn.classList.toggle('active', btn.getAttribute('data-dev') === norm);
    });
  }
}

function setQuickOmniDevice(dev) {
  const norm = (dev === 'mobile' || dev === 'both') ? dev : 'desktop';
  if (typeof setDevice === 'function') setDevice(norm);
  const omniSeg = document.getElementById('cmdQuickDeviceSeg');
  if (omniSeg) {
    omniSeg.querySelectorAll('.omni-dev-btn').forEach(btn => {
      btn.classList.toggle('active', btn.getAttribute('data-dev') === norm);
    });
  }
  const msgMap = {
    desktop: '🖥 즉시 검증 환경: [PC 데스크톱]',
    mobile: '📱 즉시 검증 환경: [Mobile 반응형]',
    both: '⚡ 즉시 검증 환경: [PC + Mobile 동시 검증]',
  };
  if (typeof showToast === 'function') showToast(msgMap[norm], 'info');
}

async function quickSwitchActiveScenarioDevice(dev) {
  const norm = (dev === 'mobile' || dev === 'both') ? dev : 'desktop';
  if (typeof setDevice === 'function') setDevice(norm);
  syncQuickDeviceSwitchersUI(norm);

  const scn = getActiveScenarioObj();
  if (!scn) return;
  scn.device = norm;

  // Immediately refresh meta row badge so UI reflects the new preset with 0 delay
  const envLabel = norm === 'mobile' ? 'Chrome Mobile 440×956' : (norm === 'both' ? 'Chrome PC(1920) + MO(440)' : 'Chrome 1920×1080');
  const chk = scn.checks || {};
  const isCartOnlyScn = (chk.cart_check !== false && chk.link_group === false && chk.visual_group === false);
  const enabledCnt = ['cart_check', 'anchor', 'external_download', 'cta_landing', 'video_play', 'overlap', 'broken_image', 'blank_area', 'overflow', 'duplicated', 'pfs_filter'].filter(k => chk[k] !== false).length;
  const checkMetaBadge = isCartOnlyScn
    ? `<span class="scn-meta-pill" style="color:#38bdf8; border-color:rgba(56,189,248,0.4); font-weight:700;"><i class="fa-solid fa-cart-shopping"></i> 카트 단독 검증</span>`
    : `<span class="scn-meta-pill"><i class="fa-solid fa-magnifying-glass-chart"></i> 페이지 검사 (${enabledCnt}/11 항목)</span>`;
  const metaRow = document.getElementById('wsScnMetaRow');
  if (metaRow) {
    metaRow.innerHTML = `
      <span class="scn-meta-pill" style="font-weight:700; color:var(--text);">${wsPrioDots(scn.priority)}</span>
      ${checkMetaBadge}
      <span class="scn-meta-pill"><i class="fa-brands fa-chrome"></i> ${envLabel}</span>
      <span class="scn-meta-pill"><i class="fa-regular fa-clock"></i> ${(scn.updated_at || scn.created_at || '').slice(0, 16)}</span>
    `;
  }

  const toastMap = {
    desktop: '🖥 실행 환경이 [PC 표준 모니터 (1920×1080)]로 전환되었습니다.',
    mobile: '📱 실행 환경이 [Mobile 뷰포트 (440×956)]로 전환되었습니다.',
    both: '⚡ 실행 환경이 [PC(1920×1080) + Mobile(440×956) 동시 검증]으로 전환되었습니다.',
  };
  if (typeof showToast === 'function') showToast(toastMap[norm], 'info');

  try {
    await fetch('/api/ws/scenarios', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        id: scn.id,
        folder_id: scn.folder_id,
        name: scn.name,
        desc: scn.desc || '',
        priority: scn.priority || 'P2',
        device: norm,
        headless: scn.headless !== false,
        mode: scn.mode || 'auto',
        concurrency: scn.concurrency || 2,
        favorite: Boolean(scn.favorite),
        checks: scn.checks || {},
        urls: scn.urls || [],
      }),
    });
  } catch (e) {
    console.warn('[QuickDevice] Failed to persist device:', e);
  }
}

function rememberNextTriageNeighbor(bugId) {
  ['scn', 'global'].forEach(scope => {
    const q = document.getElementById('triageQueue_' + scope);
    if (!q) return;
    const rows = Array.from(q.querySelectorAll('.triage-q-row'));
    const idx = rows.findIndex(r => r.getAttribute('data-bug-id') === bugId);
    if (idx >= 0) {
      const neighbor = rows[idx + 1] || rows[idx - 1];
      WS_STATE.nextFallbackBugId[scope] = neighbor ? (neighbor.getAttribute('data-bug-id') || '') : '';
    }
  });
}

function getActiveTriageInspectorScope() {
  const tabId = (typeof currentActiveTabId !== 'undefined') ? currentActiveTabId : '';
  if (tabId === 'tabKanban' && WS_STATE.globalInspectorViewMode !== 'board') {
    const q = document.getElementById('triageQueue_global');
    if (q && q.offsetParent !== null) return 'global';
  }
  if (tabId === 'tabQA' && !WS_STATE.quickUrlMode) {
    const body = document.getElementById('wsScnWatchedBugBody');
    const q = document.getElementById('triageQueue_scn');
    if ((!body || body.style.display !== 'none') && q && q.offsetParent !== null) return 'scn';
  }
  return '';
}

function handleTriageInspectorKeydown(e) {
  // 1. Zoom modal open -> Space or Escape closes it immediately
  const zoomModal = document.getElementById('ssqImgZoomModal');
  if (zoomModal && zoomModal.style.display === 'flex') {
    if (e.key === 'Escape' || e.key === ' ') {
      e.preventDefault();
      zoomModal.style.display = 'none';
    }
    return;
  }

  // 2. Not-Bug confirmation modal open -> Enter (ignore+close), 2 (close only), Escape (cancel)
  const notBugModal = document.getElementById('ssqNotBugModal');
  if (notBugModal && notBugModal.style.display === 'flex' && WS_STATE.pendingNotBugId) {
    if (e.key === 'Escape') {
      e.preventDefault();
      notBugModal.style.display = 'none';
      WS_STATE.pendingNotBugId = '';
    } else if (e.key === 'Enter') {
      e.preventDefault();
      confirmNotBugVerdict(WS_STATE.pendingNotBugId, true);
    } else if (e.key === '2') {
      e.preventDefault();
      confirmNotBugVerdict(WS_STATE.pendingNotBugId, false);
    }
    return;
  }

  // 3. Guard against typing in inputs or when any other modal/drawer is open
  if (e.ctrlKey || e.altKey || e.metaKey) return;
  const activeEl = document.activeElement;
  if (activeEl) {
    const tag = (activeEl.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'textarea' || tag === 'select' || activeEl.isContentEditable) return;
  }
  if (SREC_MODAL_STATE && SREC_MODAL_STATE.open) return;
  const blockingIds = ['wsBugDetailModal', 'wsScenarioModal', 'wsCollectionModal', 'ssqCustomPromptModal', 'ssqConsoleLogModal'];
  for (const mid of blockingIds) {
    const m = document.getElementById(mid);
    if (m && m.style.display === 'flex') return;
  }
  const drawer = document.getElementById('jiraSlideDrawer');
  if (drawer && drawer.classList.contains('open')) return;

  const scope = getActiveTriageInspectorScope();
  if (!scope) return;

  const queueEl = document.getElementById('triageQueue_' + scope);
  if (!queueEl) return;
  const rows = Array.from(queueEl.querySelectorAll('.triage-q-row'));
  if (rows.length === 0) return;

  const curId = scope === 'scn' ? WS_STATE.scnSelectedBugId : WS_STATE.globalSelectedBugId;
  let curIdx = rows.findIndex(r => r.getAttribute('data-bug-id') === curId);
  if (curIdx < 0) curIdx = 0;
  const activeBugId = rows[curIdx].getAttribute('data-bug-id');
  const activeBug = (WS_STATE.bugs || []).find(b => b.bug_id === activeBugId);
  if (!activeBug) return;

  if (e.key === 'ArrowDown' || e.key === 'j' || e.key === 'J') {
    e.preventDefault();
    const nextIdx = Math.min(rows.length - 1, curIdx + 1);
    const nextRow = rows[nextIdx];
    const nextId = nextRow.getAttribute('data-bug-id');
    if (nextId) {
      selectTriageInspectorBug(scope, nextId);
      nextRow.scrollIntoView({ block: 'nearest' });
      WS_STATE.queueScrollTop[scope] = queueEl.scrollTop;
    }
  } else if (e.key === 'ArrowUp' || e.key === 'k' || e.key === 'K') {
    e.preventDefault();
    const prevIdx = Math.max(0, curIdx - 1);
    const prevRow = rows[prevIdx];
    const prevId = prevRow.getAttribute('data-bug-id');
    if (prevId) {
      selectTriageInspectorBug(scope, prevId);
      prevRow.scrollIntoView({ block: 'nearest' });
      WS_STATE.queueScrollTop[scope] = queueEl.scrollTop;
    }
  } else if (e.key === '1') {
    e.preventDefault();
    quickBugVerdict(activeBug.bug_id, 'real_bug');
  } else if (e.key === '2') {
    e.preventDefault();
    openNotBugChoiceModal(activeBug.bug_id);
  } else if (e.key === '3') {
    e.preventDefault();
    quickSetBugStatus(activeBug.bug_id, 'resolved');
  } else if (e.key === ' ') {
    e.preventDefault();
    const evImg = (activeBug.img_src && !String(activeBug.img_src).startsWith('HTML_'))
      ? activeBug.img_src
      : (activeBug.page_screenshot || '');
    if (evImg) {
      const dInfo = wsBugHumanInfo(activeBug);
      openTriageImagePreviewModal(evImg, dInfo.headline);
    } else if (typeof showToast === 'function') {
      showToast('이 이슈에는 확대할 캡처 이미지가 없습니다.', 'info');
    }
  } else if (e.key === 'o' || e.key === 'O') {
    e.preventDefault();
    const liveHref = activeBug.location_url || activeBug.page_url || '';
    if (liveHref) {
      window.open(liveHref, '_blank');
    }
  }
}

document.addEventListener('keydown', handleTriageInspectorKeydown);

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', ensureWorkbenchPowerFeaturesDom);
} else {
  ensureWorkbenchPowerFeaturesDom();
}
