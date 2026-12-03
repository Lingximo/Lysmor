/* ==========================================================================
   Lysmor Desktop — UI controller
   - single-page app: login → consent → checks → deepseek → components →
     welcome → placeholder shell; settings reachable from topbar/sidebar
   - talks only to the local aiohttp server on 127.0.0.1
   - never stores the local token or API key in localStorage / sessionStorage
   ========================================================================== */
(function () {
  'use strict';

  var API_HEADER = 'X-Lysmor-Token';
  var DEFAULT_BASE = 'https://api.deepseek.com';
  var DEFAULT_ASTRBOT = 'http://127.0.0.1:15769';
  var DEFAULT_LINKS = {
    deepseek_keys: 'https://platform.deepseek.com/api_keys',
    watt: 'https://steampp.net/',
    astrbot: 'https://github.com/AstrBotDevs/AstrBot',
    license: 'https://www.gnu.org/licenses/agpl-3.0.html'
  };
  var SCREEN_STEP = { login: 1, consent: 2, checks: 3, deepseek: 4, components: 5, welcome: 6 };
  var MODULES = {
    chat: {
      kicker: 'CHAT', title: '聊天',
      desc: '登录、版权确认、环境检查、DeepSeek 配置与应用外壳已经就绪。与她的对话会在下一阶段接入本地聊天服务。'
    },
    video: {
      kicker: 'VIDEO', title: '视频',
      desc: '视频通话、摄像头画面与角色形象会在下一阶段接入本地视频服务；形象素材由使用者自备。'
    },
    life: {
      kicker: 'LIFE', title: '生命',
      desc: '她的精力、情绪与状态面板会在下一阶段接入本机生命服务。面板只读，不提供改写入口。'
    },
    house: {
      kicker: 'HOUSE', title: '大平层',
      desc: '可漫游的居住空间与家具布局会在下一阶段接入本机房间服务。'
    },
    gallery: {
      kicker: 'GALLERY', title: '画廊',
      desc: '她的画作与创作过程会在下一阶段接入本机画廊服务。'
    }
  };
  var ERROR_MAP = {
    network: '无法连接本机服务，请确认 Lysmor 正在运行。',
    timeout: '本机服务响应超时，请稍后重试。',
    invalid_local_token: '本地会话令牌无效。请关闭窗口后从 Lysmor 应用重新打开。',
    login_required: '登录状态已失效，请重新登录。',
    consent_required: '请先阅读并同意版权与免责声明。',
    checks_not_ready: '必需项尚未全部通过，请先完成环境检查。',
    invalid_credentials: '账号或密码不正确。',
    wrong_password: '账号或密码不正确。',
    user_not_found: '账号或密码不正确。',
    username_taken: '该用户名已存在，换一个试试。',
    user_exists: '该用户名已存在，换一个试试。',
    invalid_username: '用户名格式不正确。',
    weak_password: '密码不符合要求。',
    password_too_short: '密码太短。',
    invalid_astrbot_url: 'AstrBot 地址格式不正确。',
    unknown_link: '官方链接不可用。',
    auto_login_required: '启动设置格式不正确，请刷新后重试。',
    invalid_origin: '本地请求来源校验失败，请重试。',
    internal_error: '本地服务发生错误，请稍后重试。'
  };

  var state = {
    token: '',
    data: null,
    user: null,
    config: {},
    links: {},
    checks: { ready: false, allRequiredOk: false, items: [] },
    services: { loading: false, items: [], up: 0, total: 0 },
    screen: 'boot',
    module: 'chat',
    dsFrom: 'checks',
    compFrom: 'checks',
    settings: {
      available: false,
      loading: false,
      loaded: false,
      username: '',
      autoLogin: true,
      dataDir: '',
      version: ''
    }
  };

  var els = {};
  var fatalHandler = null;
  var modalState = null;
  var previousFocus = null;
  var componentsBusy = false;
  var settingsBusy = false;

  function $(id) { return document.getElementById(id); }

  function readToken() {
    try {
      return new URLSearchParams(window.location.search).get('t') || '';
    } catch (err) {
      return '';
    }
  }

  function initEls() {
    els.boot = $('boot');
    els.bootText = $('bootText');
    els.fatal = $('fatal');
    els.fatalTitle = $('fatalTitle');
    els.fatalText = $('fatalText');
    els.btnRetry = $('btnRetry');
    els.steps = $('steps');
    els.viewport = $('viewport');

    els.authForm = $('authForm');
    els.username = $('username');
    els.password = $('password');
    els.togglePw = $('togglePw');
    els.btnLogin = $('btnLogin');
    els.btnRegister = $('btnRegister');
    els.authAlert = $('authAlert');
    els.authHint = $('authHint');
    els.accountHint = $('accountHint');

    els.consentAlert = $('consentAlert');
    els.btnAgree = $('btnAgree');
    els.btnRefuse = $('btnRefuse');

    els.checksSummary = $('checksSummary');
    els.checksBar = $('checksBar');
    els.requiredList = $('requiredList');
    els.optionalList = $('optionalList');
    els.optionalGroup = $('optionalGroup');
    els.checksAlert = $('checksAlert');
    els.checksNote = $('checksNote');
    els.btnRecheck = $('btnRecheck');
    els.btnChecksNext = $('btnChecksNext');

    els.dsBase = $('dsBase');
    els.dsKey = $('dsKey');
    els.toggleDsKey = $('toggleDsKey');
    els.dsKeyHint = $('dsKeyHint');
    els.dsStatus = $('dsStatus');
    els.dsStatusText = $('dsStatusText');
    els.dsAlert = $('dsAlert');
    els.btnDsBack = $('btnDsBack');
    els.btnDsSave = $('btnDsSave');
    els.btnGetKey = $('btnGetKey');

    els.wattLinkText = $('wattLinkText');
    els.btnWattOpen = $('btnWattOpen');
    els.btnWattCopy = $('btnWattCopy');
    els.astrbotLinkText = $('astrbotLinkText');
    els.btnAstrbotOpen = $('btnAstrbotOpen');
    els.astrbotForm = $('astrbotForm');
    els.astrbotUrl = $('astrbotUrl');
    els.btnAstrbotTest = $('btnAstrbotTest');
    els.astrbotStatus = $('astrbotStatus');
    els.astrbotAlert = $('astrbotAlert');
    els.btnComponentsBack = $('btnComponentsBack');
    els.btnComponentsDone = $('btnComponentsDone');
    els.btnComponentsSkip = $('btnComponentsSkip');

    els.welcomeUser = $('welcomeUser');
    els.welcomeChecks = $('welcomeChecks');
    els.btnEnter = $('btnEnter');

    els.sideNav = $('sideNav');
    els.sideUser = $('sideUser');
    els.userAvatar = $('userAvatar');
    els.moduleKicker = $('moduleKicker');
    els.moduleTitle = $('moduleTitle');
    els.moduleDesc = $('moduleDesc');
    els.wsStatus = $('wsStatus');
    els.servicePanel = $('servicePanel');
    els.serviceNote = $('serviceNote');
    els.serviceList = $('serviceList');
    els.btnRefreshServices = $('btnRefreshServices');

    els.btnTopSettings = $('btnTopSettings');
    els.btnSideSettings = $('btnSideSettings');
    els.settingsAlert = $('settingsAlert');
    els.settingsUsername = $('settingsUsername');
    els.settingsDataDir = $('settingsDataDir');
    els.settingsVersion = $('settingsVersion');
    els.settingsVersionChip = $('settingsVersionChip');
    els.autoLoginToggle = $('autoLoginToggle');
    els.autoLoginHint = $('autoLoginHint');
    els.autoLoginState = $('autoLoginState');
    els.pwForm = $('pwForm');
    els.oldPassword = $('oldPassword');
    els.newPassword = $('newPassword');
    els.confirmPassword = $('confirmPassword');
    els.pwAlert = $('pwAlert');
    els.btnChangePassword = $('btnChangePassword');
    els.btnSettingsDeepseek = $('btnSettingsDeepseek');
    els.btnSettingsWatt = $('btnSettingsWatt');
    els.btnSettingsAstrbot = $('btnSettingsAstrbot');
    els.deepseekStatusChip = $('deepseekStatusChip');
    els.astrbotStatusChip = $('astrbotStatusChip');
    els.btnSettingsBack = $('btnSettingsBack');
    els.btnSettingsLogout = $('btnSettingsLogout');

    els.modal = $('modal');
    els.modalKicker = $('modalKicker');
    els.modalTitle = $('modalTitle');
    els.modalBody = $('modalBody');
    els.modalCancel = $('modalCancel');
    els.modalConfirm = $('modalConfirm');
    els.toasts = $('toasts');
  }

  /* ------------------------------------------------------------------ *
   * Local API
   * ------------------------------------------------------------------ */

  async function api(path, options) {
    options = options || {};
    var method = options.method || 'GET';
    var timeout = options.timeout || 20000;
    var controller = new AbortController();
    var timer = window.setTimeout(function () { controller.abort(); }, timeout);
    var headers = {
      'Accept': 'application/json',
      'X-Requested-With': 'LysmorDesktop'
    };
    if (state.token) headers[API_HEADER] = state.token;
    var init = {
      method: method,
      cache: 'no-store',
      credentials: 'same-origin',
      headers: headers,
      signal: controller.signal
    };
    if (options.body !== undefined) {
      headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(options.body);
    }
    try {
      var response = await fetch(path, init);
      var data = {};
      try { data = await response.json(); } catch (err) { data = {}; }
      if (response.status === 403 && data && data.error === 'invalid_local_token') {
        showFatal({
          title: '本地会话已失效',
          message: '本地会话令牌无效或已过期。请关闭窗口后从 Lysmor 应用重新打开。',
          retry: false
        });
      }
      return {
        ok: response.ok && data.ok !== false,
        status: response.status,
        data: data || {}
      };
    } catch (err) {
      var aborted = err && err.name === 'AbortError';
      return {
        ok: false,
        status: 0,
        data: { ok: false, error: aborted ? 'timeout' : 'network' }
      };
    } finally {
      window.clearTimeout(timer);
    }
  }

  /* ------------------------------------------------------------------ *
   * Small UI helpers
   * ------------------------------------------------------------------ */

  function iconSvg(name) {
    return '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><use href="#i-' + name + '"></use></svg>';
  }

  function showAlert(element, message, variant) {
    if (!element) return;
    element.classList.remove('is-ok', 'is-warn', 'is-info');
    if (variant) element.classList.add(variant);
    var text = element.querySelector('.alert-text');
    if (text) text.textContent = String(message || '');
    element.hidden = false;
  }

  function clearAlert(element) {
    if (!element) return;
    element.hidden = true;
    element.classList.remove('is-ok', 'is-warn', 'is-info');
    var text = element.querySelector('.alert-text');
    if (text) text.textContent = '';
  }

  function setLoading(button, loading) {
    if (!button) return;
    button.classList.toggle('is-loading', !!loading);
    if (loading) {
      button.setAttribute('aria-busy', 'true');
      if (!button.dataset.wasDisabled) button.dataset.wasDisabled = button.disabled ? '1' : '0';
      button.disabled = true;
    } else {
      button.removeAttribute('aria-busy');
      button.disabled = button.dataset.wasDisabled === '1';
      button.dataset.wasDisabled = '';
    }
  }

  function toast(message, kind, duration) {
    if (!els.toasts) return;
    kind = kind || 'info';
    var node = document.createElement('div');
    node.className = 'toast' + (kind !== 'info' ? ' is-' + kind : '');
    node.innerHTML = iconSvg(kind === 'ok' ? 'check' : kind === 'bad' ? 'x' : kind === 'warn' ? 'warn' : 'info');
    var text = document.createElement('p');
    text.textContent = String(message || '');
    node.appendChild(text);
    els.toasts.appendChild(node);
    while (els.toasts.children.length > 3) {
      els.toasts.removeChild(els.toasts.firstElementChild);
    }
    window.setTimeout(function () {
      node.classList.add('is-out');
      window.setTimeout(function () {
        if (node.parentNode) node.parentNode.removeChild(node);
      }, 320);
    }, duration || 3600);
  }

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch (err) {
      /* fall through */
    }
    var area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', 'readonly');
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    var copied = false;
    try { copied = document.execCommand('copy'); } catch (err) { copied = false; }
    document.body.removeChild(area);
    return copied;
  }

  function friendlyError(data, fallback) {
    if (data && typeof data.error === 'string' && ERROR_MAP[data.error]) {
      return ERROR_MAP[data.error];
    }
    if (data) {
      var detail = data.detail || data.message;
      if (typeof detail === 'string' && detail.trim()) return detail.trim();
      var raw = data.error || data.code;
      if (typeof raw === 'string' && raw.trim() && /[\u4e00-\u9fa5]/.test(raw)) return raw.trim();
    }
    return fallback || '操作失败，请重试。';
  }

  function friendlyTestDetail(raw) {
    if (!raw) return '请检查 API Key、API Base 与网络连接。';
    var text = String(raw).trim();
    var low = text.toLowerCase();
    if (/unauthorized|invalid.*(key|token)|authentication|401/.test(low)) {
      return 'API Key 无效或已过期（' + text + '）。';
    }
    if (/timeout|timed out|超时/.test(low)) {
      return '请求超时，请检查网络后重试（' + text + '）。';
    }
    if (/connect|network|dns|ssl|refused|unreachable/.test(low)) {
      return '无法连接 DeepSeek 接口（' + text + '）。';
    }
    return text.length > 180 ? text.slice(0, 180) + '…' : text;
  }

  function displayName() {
    var user = state.user || {};
    return String(user.username || user.name || '你');
  }

  function avatarLetter() {
    var name = displayName().trim();
    return (name.charAt(0) || 'L').toUpperCase();
  }

  /* ------------------------------------------------------------------ *
   * Boot / fatal
   * ------------------------------------------------------------------ */

  function showBoot(message) {
    if (!els.boot) return;
    els.bootText.textContent = message || '正在连接本地服务…';
    els.boot.classList.remove('is-out');
    els.boot.hidden = false;
  }

  function hideBoot() {
    if (!els.boot || els.boot.hidden) return;
    els.boot.classList.add('is-out');
    window.setTimeout(function () { els.boot.hidden = true; }, 380);
  }

  function showFatal(options) {
    options = options || {};
    els.fatalTitle.textContent = options.title || '无法连接本地服务';
    els.fatalText.textContent = options.message || '请关闭窗口后从 Lysmor 应用重新打开。';
    els.btnRetry.textContent = options.retryLabel || '重试';
    els.btnRetry.hidden = options.retry === false;
    fatalHandler = typeof options.onRetry === 'function' ? options.onRetry : null;
    els.fatal.hidden = false;
    hideBoot();
  }

  function hideFatal() {
    els.fatal.hidden = true;
  }

  function showRefusedExit() {
    showFatal({
      title: '拒绝已记录',
      message: '你的拒绝决定已保存在本机。应用将退出；如果窗口没有自动关闭，请手动关闭它。',
      retryLabel: '关闭窗口',
      onRetry: tryCloseWindow
    });
    window.setTimeout(tryCloseWindow, 900);
  }

  function tryCloseWindow() {
    try {
      if (window.pywebview && window.pywebview.api && typeof window.pywebview.api.close === 'function') {
        window.pywebview.api.close();
        return;
      }
    } catch (err) { /* ignore */ }
    try { window.close(); } catch (err) { /* ignore */ }
  }

  async function boot() {
    hideFatal();
    showBoot('正在连接本地服务…');
    if (!state.token) {
      showFatal({
        title: '无法连接本地服务',
        message: '本地会话令牌缺失。请关闭此窗口，然后从 Lysmor 应用重新打开。',
        retry: false
      });
      return;
    }
    var res = await api('/api/state', { timeout: 12000 });
    if (!res.ok) {
      if (res.status === 403) {
        showFatal({
          title: '本地会话已失效',
          message: '本地会话令牌无效或已过期。请关闭窗口后从 Lysmor 应用重新打开。',
          retry: false
        });
        return;
      }
      showFatal({
        title: '无法连接本地服务',
        message: friendlyError(res.data, '本地服务没有响应。请确认 Lysmor 正在运行。'),
        retryLabel: '重试',
        onRetry: boot
      });
      return;
    }
    await applyState(res.data);
    hideBoot();
  }

  async function applyState(data) {
    state.data = data || {};
    state.user = data.user || null;
    state.config = data.config || {};
    state.links = Object.assign({}, DEFAULT_LINKS, data.links || {});
    state.checks = normalizeChecks(data.checks);

    if (!data.authenticated) {
      state.user = null;
      updateLoginHints(data);
      showScreen('login');
      return;
    }

    if (data.needs_consent) {
      showScreen('consent');
      return;
    }

    showBoot('正在检查本机环境…');
    if (!state.checks.ready) {
      var checked = await refreshChecks({ silent: true });
      hideBoot();
      if (!checked.ok) {
        showScreen('checks');
        renderChecks();
        showAlert(els.checksAlert, friendlyError(checked.data, '环境检查失败，请点击「重新检查」。'), 'is-warn');
        return;
      }
    } else {
      hideBoot();
    }

    if (state.checks.ready) {
      showMainScreen();
    } else {
      showScreen('checks');
      renderChecks();
    }
  }

  /* ------------------------------------------------------------------ *
   * Screen routing
   * ------------------------------------------------------------------ */

  function showScreen(name) {
    if (!name) return;
    state.screen = name;
    document.body.setAttribute('data-screen', name);
    var sections = document.querySelectorAll('.screen');
    Array.prototype.forEach.call(sections, function (section) {
      var active = section.getAttribute('data-screen') === name;
      section.hidden = !active;
      section.classList.remove('is-in');
    });
    var current = document.querySelector('.screen[data-screen="' + name + '"]');
    if (!current) return;
    updateSteps(name);
    syncAccountChrome();
    if (els.viewport) els.viewport.scrollTop = 0;
    void current.offsetWidth;
    current.classList.add('is-in');

    if (name === 'login') {
      window.setTimeout(function () {
        if (state.screen === 'login' && els.username && !els.username.value) els.username.focus();
      }, 280);
      document.title = 'Lysmor · 登录';
    } else if (name === 'welcome') {
      window.setTimeout(function () {
        if (state.screen === 'welcome' && els.btnEnter) els.btnEnter.focus();
      }, 600);
      document.title = 'Lysmor';
    } else if (name === 'main') {
      document.title = 'Lysmor · ' + MODULES[state.module].title;
    } else if (name === 'settings') {
      document.title = 'Lysmor · 设置';
    } else {
      document.title = 'Lysmor';
    }
  }

  function syncAccountChrome() {
    if (els.btnTopSettings) els.btnTopSettings.hidden = !state.user;
  }

  function updateSteps(name) {
    var step = SCREEN_STEP[name] || 0;
    if (!els.steps) return;
    var items = els.steps.querySelectorAll('.step');
    Array.prototype.forEach.call(items, function (item, index) {
      var number = index + 1;
      item.classList.toggle('is-current', number === step);
      item.classList.toggle('is-done', number < step);
      if (number === step) item.setAttribute('aria-current', 'step');
      else item.removeAttribute('aria-current');
    });
  }

  function navigate(name) {
    if (name === 'deepseek') { openDeepSeekScreen(); return; }
    if (name === 'components') { openComponentsScreen(); return; }
    if (name === 'checks') { showScreen('checks'); renderChecks(); return; }
    if (SCREEN_STEP[name] || name === 'main') { showScreen(name); return; }
    showScreen('checks');
  }

  /* ------------------------------------------------------------------ *
   * Login / register
   * ------------------------------------------------------------------ */

  function updateLoginHints(data) {
    if (data && data.has_account === false) {
      els.authHint.textContent = '这台电脑还没有本机账号，先注册一个。';
      els.accountHint.hidden = false;
      els.accountHint.textContent = '首次使用？填写账号和密码，点击「注册」创建本机账号。';
    } else if (data && data.has_account) {
      els.authHint.textContent = '检测到本机已有账号，可直接登录。';
      els.accountHint.hidden = false;
      els.accountHint.textContent = '忘记密码无法找回；请使用注册时设置的密码。';
    } else {
      els.authHint.textContent = '账号只保存在这台电脑。';
      els.accountHint.hidden = true;
    }
  }

  async function submitAuth(mode) {
    clearAlert(els.authAlert);
    var username = (els.username.value || '').trim();
    var password = els.password.value || '';

    if (!username) {
      showAlert(els.authAlert, '请输入本机账号名。');
      els.username.focus();
      return;
    }
    if (username.length > 64) {
      showAlert(els.authAlert, '账号名不能超过 64 个字符。');
      els.username.focus();
      return;
    }
    if (/[\u0000-\u001f\u007f]/.test(username)) {
      showAlert(els.authAlert, '账号名包含不允许的控制字符。');
      els.username.focus();
      return;
    }
    if (!password) {
      showAlert(els.authAlert, '请输入密码。');
      els.password.focus();
      return;
    }
    if (mode === 'register' && password.length < 8) {
      showAlert(els.authAlert, '为了安全，注册密码请至少 8 位。');
      els.password.focus();
      return;
    }

    var button = mode === 'register' ? els.btnRegister : els.btnLogin;
    var other = mode === 'register' ? els.btnLogin : els.btnRegister;
    setLoading(button, true);
    other.disabled = true;
    clearAlert(els.authAlert);

    var res = await api('/api/auth/' + mode, {
      method: 'POST',
      body: { username: username, password: password },
      timeout: 20000
    });

    setLoading(button, false);
    other.disabled = false;

    if (!res.ok) {
      showAlert(els.authAlert, friendlyError(res.data, mode === 'register' ? '注册失败，请重试。' : '登录失败，请重试。'));
      els.password.select();
      return;
    }

    els.password.value = '';
    var user = res.data.user || null;
    if (user) state.user = user;
    if (res.data && res.data.warning) toast(String(res.data.warning), 'warn', 6000);
    toast(mode === 'register' ? '本机账号已创建。' : '已登录本机账号。', 'ok');
    await routeAfterAuth();
  }

  async function routeAfterAuth() {
    var res = await api('/api/state', { timeout: 12000 });
    if (!res.ok) {
      showFatal({
        title: '无法读取本机状态',
        message: friendlyError(res.data, '本地服务没有响应，请重试。'),
        retryLabel: '重试',
        onRetry: boot
      });
      return;
    }
    var data = res.data;
    state.data = data;
    state.user = data.user || state.user;
    state.config = data.config || {};
    state.links = Object.assign({}, DEFAULT_LINKS, data.links || {});
    state.checks = normalizeChecks(data.checks);
    resetSettingsCache();

    if (data.needs_consent) {
      showScreen('consent');
      return;
    }

    showScreen('checks');
    renderChecks();
    var checked = await refreshChecks({ silent: true });
    renderChecks();
    if (!checked.ok) {
      showAlert(els.checksAlert, friendlyError(checked.data, '自动检查未完成，请点击「重新检查」。'), 'is-warn');
      return;
    }
    if (state.checks.ready) showMainScreen();
  }

  /* ------------------------------------------------------------------ *
   * Consent
   * ------------------------------------------------------------------ */

  async function agreeConsent() {
    clearAlert(els.consentAlert);
    setLoading(els.btnAgree, true);
    els.btnRefuse.disabled = true;
    var res = await api('/api/consent', {
      method: 'POST',
      body: { accepted: true },
      timeout: 12000
    });
    setLoading(els.btnAgree, false);
    els.btnRefuse.disabled = false;

    if (!res.ok) {
      showAlert(els.consentAlert, friendlyError(res.data, '确认失败，请重试。'));
      return;
    }
    toast('已记录你的同意决定。', 'ok');
    showScreen('checks');
    renderChecks();
    var checked = await refreshChecks({ silent: true });
    renderChecks();
    if (!checked.ok) {
      showAlert(els.checksAlert, friendlyError(checked.data, '自动检查未完成，请点击「重新检查」。'), 'is-warn');
    }
  }

  function askRefuse() {
    openModal({
      kicker: 'DECLINE',
      title: '拒绝并退出？',
      body: '拒绝版权与免责声明后无法继续使用 Lysmor，应用将退出。你的拒绝决定会记录在本机，之后仍可重新启动并再次选择。',
      confirmLabel: '确认拒绝',
      danger: true,
      onConfirm: refuseConsent
    });
  }

  async function refuseConsent(button) {
    setLoading(button, true);
    var res = await api('/api/consent', {
      method: 'POST',
      body: { accepted: false },
      timeout: 12000
    });
    setLoading(button, false);
    closeModal();
    if (!res.ok) {
      toast('无法记录拒绝决定：' + friendlyError(res.data, '本地服务未响应。'), 'bad', 6000);
    }
    /* optional hook: newer backends may expose /api/exit */
    try { await api('/api/exit', { method: 'GET', timeout: 2500 }); } catch (err) { /* ignore */ }
    showRefusedExit();
  }

  /* ------------------------------------------------------------------ *
   * Environment checks
   * ------------------------------------------------------------------ */

  function normalizeChecks(raw) {
    var result = { ready: false, allRequiredOk: false, items: [] };
    if (!raw) return result;
    var items = [];
    if (Array.isArray(raw)) {
      items = raw;
    } else if (typeof raw === 'object') {
      if (Array.isArray(raw.items)) items = raw.items;
      else if (Array.isArray(raw.checks)) items = raw.checks;
      if (typeof raw.ready === 'boolean') result.ready = raw.ready;
    }
    result.items = items.map(function (item, index) {
      if (!item || typeof item !== 'object') item = {};
      var id = String(item.id || item.key || item.name || ('item-' + index));
      var label = String(item.label || item.title || item.name || id);
      var required = item.required === undefined ? !item.optional : !!item.required;
      var ok = item.ok !== undefined ? !!item.ok : !!(item.passed !== undefined ? item.passed : item.pass);
      var detail = item.detail === null || item.detail === undefined ? '' : String(item.detail);
      var action = null;
      if (typeof item.action === 'string' && item.action.trim()) action = item.action.trim();
      else if (item.action && typeof item.action === 'object') action = item.action;
      return { id: id, label: label, required: required, ok: ok, detail: detail, action: action };
    });
    var requiredItems = result.items.filter(function (item) { return item.required; });
    var allRequiredOk = requiredItems.length > 0 && requiredItems.every(function (item) { return item.ok; });
    result.allRequiredOk = allRequiredOk;
    result.ready = result.ready || allRequiredOk;
    return result;
  }

  async function refreshChecks(options) {
    options = options || {};
    if (options.button) setLoading(options.button, true);
    if (!options.silent) setChecksLoading(true);
    clearAlert(els.checksAlert);
    var res = await api('/api/check', { method: 'POST', body: {}, timeout: 30000 });
    if (options.button) setLoading(options.button, false);
    setChecksLoading(false);
    if (res.ok && res.data && res.data.checks) {
      state.checks = normalizeChecks(res.data.checks);
      return { ok: true, data: res.data };
    }
    return { ok: false, data: res.data };
  }

  function setChecksLoading(loading) {
    if (!els.requiredList || !els.optionalList) return;
    els.requiredList.classList.toggle('is-loading', !!loading);
    els.optionalList.classList.toggle('is-loading', !!loading);
  }

  function findCheck(matcher) {
    for (var i = 0; i < state.checks.items.length; i += 1) {
      var item = state.checks.items[i];
      if (matcher.test(item.id + ' ' + item.label)) return item;
    }
    return null;
  }

  function buildCheckRow(item, index) {
    var row = document.createElement('div');
    row.className = 'check-row' + (item.ok ? ' is-ok' : ' is-bad') + (item.required ? '' : ' is-optional');
    row.style.animationDelay = Math.min(index * 45, 270) + 'ms';

    var status = document.createElement('span');
    status.className = 'check-status';
    status.innerHTML = iconSvg(item.ok ? 'check' : (item.required ? 'x' : 'dash'));

    var main = document.createElement('div');
    main.className = 'check-main';
    var title = document.createElement('div');
    title.className = 'check-title';
    var name = document.createElement('span');
    name.textContent = item.label;
    title.appendChild(name);
    var badge = document.createElement('span');
    badge.className = 'chip chip--sm ' + (item.required ? (item.ok ? 'chip--ok' : 'chip--bad') : 'chip--ghost');
    badge.textContent = item.required ? (item.ok ? '必需 · 已通过' : '必需 · 未通过') : (item.ok ? '可选 · 已就绪' : '可选');
    title.appendChild(badge);
    main.appendChild(title);
    if (item.detail) {
      var detail = document.createElement('p');
      detail.className = 'check-detail';
      detail.textContent = item.detail;
      main.appendChild(detail);
    }

    var actions = document.createElement('div');
    actions.className = 'check-actions';
    var action = resolveItemAction(item);
    if (action) {
      var button = document.createElement('button');
      button.type = 'button';
      button.className = 'btn btn-ghost btn-sm';
      button.textContent = action.label;
      button.addEventListener('click', function () { action.run(); });
      actions.appendChild(button);
    }

    row.appendChild(status);
    row.appendChild(main);
    row.appendChild(actions);
    return row;
  }

  function buildEmptyCheckRow(message, detail) {
    var row = document.createElement('div');
    row.className = 'check-row is-optional';
    var status = document.createElement('span');
    status.className = 'check-status';
    status.innerHTML = iconSvg('dash');
    var main = document.createElement('div');
    main.className = 'check-main';
    var title = document.createElement('div');
    title.className = 'check-title';
    title.textContent = message;
    main.appendChild(title);
    if (detail) {
      var note = document.createElement('p');
      note.className = 'check-detail';
      note.textContent = detail;
      main.appendChild(note);
    }
    row.appendChild(status);
    row.appendChild(main);
    row.appendChild(document.createElement('div'));
    return row;
  }

  function renderChecks() {
    var checks = state.checks || { items: [], allRequiredOk: false };
    var required = checks.items.filter(function (item) { return item.required; });
    var optional = checks.items.filter(function (item) { return !item.required; });
    var okCount = required.filter(function (item) { return item.ok; }).length;

    if (els.requiredList) {
      els.requiredList.textContent = '';
      if (required.length === 0) {
        els.requiredList.appendChild(buildEmptyCheckRow('尚未获取检查结果', '点击「重新检查」读取本机环境状态。'));
      } else {
        required.forEach(function (item, index) {
          els.requiredList.appendChild(buildCheckRow(item, index));
        });
      }
    }

    if (els.optionalList) {
      els.optionalList.textContent = '';
      if (optional.length === 0) {
        els.optionalGroup.hidden = true;
        els.optionalList.hidden = true;
      } else {
        els.optionalGroup.hidden = false;
        els.optionalList.hidden = false;
        optional.forEach(function (item, index) {
          els.optionalList.appendChild(buildCheckRow(item, index));
        });
      }
    }

    if (els.checksSummary) {
      els.checksSummary.textContent = '必需项 ' + okCount + ' / ' + required.length;
    }
    if (els.checksBar) {
      var pct = required.length ? Math.round((okCount / required.length) * 100) : 0;
      els.checksBar.style.width = pct + '%';
    }

    var allOk = checks.allRequiredOk;
    if (els.btnChecksNext) {
      els.btnChecksNext.disabled = !allOk;
      els.btnChecksNext.setAttribute('aria-disabled', allOk ? 'false' : 'true');
    }
    if (els.checksNote) {
      els.checksNote.classList.remove('is-ok', 'is-bad');
      if (required.length === 0) {
        els.checksNote.textContent = '尚未获取检查结果，请点击「重新检查」。';
      } else if (allOk) {
        els.checksNote.textContent = '环境就绪：全部必需项已通过，可以继续下一步。';
        els.checksNote.classList.add('is-ok');
      } else {
        var missing = required.filter(function (item) { return !item.ok; }).map(function (item) { return item.label; });
        var shown = missing.slice(0, 3).join('、');
        if (missing.length > 3) shown += ' 等 ' + missing.length + ' 项';
        els.checksNote.textContent = '还有 ' + missing.length + ' 项必需检查未通过：' + shown + '。完成配置后才能进入下一步。';
        els.checksNote.classList.add('is-bad');
      }
    }
  }

  function resolveItemAction(item) {
    var combined = (item.id + ' ' + item.label).toLowerCase();
    if (item.action) {
      if (typeof item.action === 'string') {
        var value = item.action;
        if (/^https?:\/\//i.test(value)) {
          var linkName = officialKeyForUrl(value);
          if (linkName) {
            return {
              label: linkName === 'watt' ? '打开下载页' : '打开官网',
              run: function () { openOfficial(linkName); }
            };
          }
          return { label: '复制链接', run: function () { openExternal(value); } };
        }
        if (SCREEN_STEP[value] || value === 'main') {
          return { label: screenActionLabel(value), run: function () { navigate(value); } };
        }
        if (DEFAULT_LINKS[value]) {
          return { label: '打开官方页面', run: function () { openOfficial(value); } };
        }
        if (value === 'recheck') {
          return { label: '重新检查', run: function () { runRecheck(); } };
        }
        return { label: '处理', run: function () { navigate('checks'); } };
      }
      var label = String(item.action.label || '处理');
      if (item.action.screen) return { label: label, run: function () { navigate(String(item.action.screen)); } };
      if (item.action.url) return { label: label, run: function () { openExternal(String(item.action.url)); } };
      if (item.action.link) return { label: label, run: function () { openOfficial(String(item.action.link)); } };
      if (item.action.type === 'recheck') return { label: label, run: function () { runRecheck(); } };
    }

    if (item.ok) {
      if (/deepseek|api.?key|模型/.test(combined)) {
        return { label: '修改配置', run: openDeepSeekScreen };
      }
      return null;
    }

    if (/consent|声明|版权/.test(combined)) return { label: '去同意', run: function () { showScreen('consent'); } };
    if (/account|login|auth|账号|登录/.test(combined)) return { label: '重新登录', run: relogin };
    if (/deepseek|api.?key|模型/.test(combined)) return { label: '去配置', run: openDeepSeekScreen };
    if (/watt/.test(combined)) return { label: '打开下载页', run: function () { openOfficial('watt'); } };
    if (/astrbot/.test(combined)) return { label: '去设置', run: openComponentsScreen };
    return null;
  }

  function officialKeyForUrl(url) {
    var keys = Object.keys(DEFAULT_LINKS);
    var normalized = String(url || '').replace(/\/+$/, '');
    for (var i = 0; i < keys.length; i += 1) {
      var key = keys[i];
      var known = (state.links[key] || DEFAULT_LINKS[key] || '').replace(/\/+$/, '');
      if (known && normalized === known) return key;
      if (key === 'astrbot' && normalized.indexOf(known) === 0) return key;
    }
    return null;
  }

  function screenActionLabel(screen) {
    if (screen === 'deepseek') return '去配置';
    if (screen === 'consent') return '去同意';
    if (screen === 'login') return '重新登录';
    if (screen === 'components') return '去设置';
    return '继续';
  }

  async function runRecheck() {
    clearAlert(els.checksAlert);
    var result = await refreshChecks({ button: els.btnRecheck });
    if (!result.ok) {
      showAlert(els.checksAlert, friendlyError(result.data, '环境检查失败，请重试。'), 'is-warn');
      return;
    }
    renderChecks();
    toast(state.checks.allRequiredOk ? '环境检查通过，全部必需项就绪。' : '检查完成，仍有必需项未通过。',
      state.checks.allRequiredOk ? 'ok' : 'warn');
  }

  async function relogin() {
    try { await api('/api/auth/logout', { method: 'POST', body: {}, timeout: 8000 }); } catch (err) { /* ignore */ }
    state.user = null;
    state.checks = normalizeChecks(null);
    updateLoginHints({ has_account: true });
    showScreen('login');
    toast('已退出当前本机会话，请重新登录。', 'info');
  }

  /* ------------------------------------------------------------------ *
   * DeepSeek
   * ------------------------------------------------------------------ */

  function openDeepSeekScreen(from) {
    state.dsFrom = from === 'settings' ? 'settings' : 'checks';
    clearAlert(els.dsAlert);
    var base = state.config.api_base || DEFAULT_BASE;
    if (!els.dsBase.value || els.dsBase.dataset.auto === '1') {
      els.dsBase.value = base;
      els.dsBase.dataset.auto = '1';
    }
    els.dsKey.value = '';
    updateDeepSeekStatus();
    showScreen('deepseek');
    window.setTimeout(function () {
      if (state.screen === 'deepseek' && els.dsKey) els.dsKey.focus();
    }, 280);
  }

  function updateDeepSeekStatus() {
    if (!els.dsStatus) return;
    els.dsStatus.hidden = false;
    els.dsStatus.classList.remove('is-ok', 'is-warn');
    var item = findCheck(/deepseek|api.?key|模型/i);
    var configured = !!state.config.deepseek_configured;
    if (item && item.ok) {
      els.dsStatus.classList.add('is-ok');
      els.dsStatusText.textContent = '已配置 · 连接正常';
    } else if (configured) {
      els.dsStatus.classList.add('is-warn');
      els.dsStatusText.textContent = '已保存 · 待验证';
    } else {
      els.dsStatusText.textContent = '未配置';
    }
    els.dsKeyHint.textContent = configured
      ? '已保存一个 Key（不会回显）。输入新的 Key 可覆盖。'
      : '保存后会立即发起一次最小请求验证 Key，只用于本机。';
  }

  async function saveDeepSeek() {
    clearAlert(els.dsAlert);
    var base = (els.dsBase.value || '').trim() || DEFAULT_BASE;
    var key = (els.dsKey.value || '').trim();

    if (!/^https?:\/\//i.test(base)) {
      showAlert(els.dsAlert, 'API Base 需要以 http:// 或 https:// 开头。');
      els.dsBase.focus();
      return;
    }
    if (!key) {
      showAlert(els.dsAlert, '请输入 DeepSeek API Key。Key 只保存在本机。');
      els.dsKey.focus();
      return;
    }

    setLoading(els.btnDsSave, true);
    var res = await api('/api/deepseek', {
      method: 'POST',
      body: { key: key, base_url: base },
      timeout: 45000
    });
    setLoading(els.btnDsSave, false);

    if (res.data && res.data.checks) state.checks = normalizeChecks(res.data.checks);
    state.config.api_base = base;
    if (res.status !== 0) state.config.deepseek_configured = true;
    updateDeepSeekStatus();

    if (res.ok) {
      els.dsKey.value = '';
      showAlert(els.dsAlert, '连接成功：Key 已加密保存在本机，测试请求通过。', 'is-ok');
      toast('DeepSeek 连接成功。', 'ok');
      window.setTimeout(function () {
        if (state.screen === 'deepseek') {
          if (state.dsFrom === 'settings') {
            state.dsFrom = 'checks';
            openSettingsScreen();
            return;
          }
          showScreen('checks');
          renderChecks();
        }
      }, 1200);
      return;
    }

    var detail = res.data && (res.data.detail || res.data.error);
    showAlert(els.dsAlert, '测试未通过：' + friendlyTestDetail(detail) +
      ' 填写的 Key 已保存但暂未验证，可检查后重试。', 'is-info');
  }

  /* ------------------------------------------------------------------ *
   * Optional components
   * ------------------------------------------------------------------ */

  function openComponentsScreen(from) {
    state.compFrom = from === 'settings' ? 'settings' : 'checks';
    clearAlert(els.astrbotAlert);
    if (els.astrbotStatus) els.astrbotStatus.hidden = true;
    els.astrbotUrl.value = state.config.astrbot_url || DEFAULT_ASTRBOT;
    updateLinkLabels();
    var item = findCheck(/astrbot/i);
    if (item && item.ok) {
      setTestResult('ok', '上次检查：AstrBot 可连接。' + (item.detail ? ' ' + item.detail : ''));
    } else if (item && item.detail) {
      setTestResult('warn', '上次检查：' + item.detail);
    }
    showScreen('components');
  }

  function updateLinkLabels() {
    var watt = state.links.watt || DEFAULT_LINKS.watt;
    var astrbot = state.links.astrbot || DEFAULT_LINKS.astrbot;
    if (els.wattLinkText) els.wattLinkText.textContent = watt;
    if (els.astrbotLinkText) els.astrbotLinkText.textContent = astrbot.replace(/^https?:\/\//i, '').replace(/\/$/, '');
  }

  function setTestResult(kind, message) {
    if (!els.astrbotStatus) return;
    els.astrbotStatus.hidden = false;
    els.astrbotStatus.classList.remove('is-ok', 'is-bad', 'is-warn');
    if (kind) els.astrbotStatus.classList.add('is-' + kind);
    els.astrbotStatus.textContent = message;
  }

  async function testAstrbot() {
    if (!els.astrbotUrl) return;
    clearAlert(els.astrbotAlert);
    els.astrbotStatus.hidden = true;
    var url = (els.astrbotUrl.value || '').trim();
    if (!url) {
      showAlert(els.astrbotAlert, '请填写 AstrBot 本地地址，或直接跳过这一项。');
      els.astrbotUrl.focus();
      return;
    }
    if (!/^https?:\/\//i.test(url)) {
      showAlert(els.astrbotAlert, '地址需要以 http:// 或 https:// 开头，例如 ' + DEFAULT_ASTRBOT + '。');
      els.astrbotUrl.focus();
      return;
    }

    setLoading(els.btnAstrbotTest, true);
    var res = await api('/api/component', {
      method: 'POST',
      body: { astrbot_url: url },
      timeout: 20000
    });
    setLoading(els.btnAstrbotTest, false);

    if (res.ok) {
      if (res.data && res.data.checks) state.checks = normalizeChecks(res.data.checks);
      state.config.astrbot_url = url;
      renderChecks();
      var item = findCheck(/astrbot/i);
      if (item && item.ok) {
        setTestResult('ok', '已连接 AstrBot。' + (item.detail ? ' ' + item.detail : ''));
        toast('AstrBot 连接成功。', 'ok');
      } else if (item) {
        setTestResult('warn', '地址已保存，但探测未通过：' + (item.detail || '无法访问该地址。'));
      } else {
        setTestResult('ok', '地址已保存。');
        toast('AstrBot 地址已保存。', 'ok');
      }
      return;
    }

    if (res.status === 404) {
      var reachable = await probeLocalUrl(url);
      setTestResult(reachable ? 'warn' : 'bad',
        reachable
          ? '地址可访问（浏览器探测）；完整检测需要后端支持。'
          : '无法访问该地址，请确认 AstrBot 已启动且端口正确。');
      return;
    }

    showAlert(els.astrbotAlert, friendlyError(res.data, '测试失败，请重试。'));
  }

  async function probeLocalUrl(url) {
    var controller = new AbortController();
    var timer = window.setTimeout(function () { controller.abort(); }, 3500);
    try {
      await fetch(url, { mode: 'no-cors', cache: 'no-store', signal: controller.signal });
      return true;
    } catch (err) {
      return false;
    } finally {
      window.clearTimeout(timer);
    }
  }

  async function finishComponents() {
    if (componentsBusy) return;
    componentsBusy = true;
    els.btnComponentsDone.disabled = true;
    els.btnComponentsBack.disabled = true;
    els.btnComponentsSkip.disabled = true;
    setLoading(els.btnComponentsDone, true);
    var result = await refreshChecks({ silent: true });
    setLoading(els.btnComponentsDone, false);
    els.btnComponentsDone.disabled = false;
    els.btnComponentsBack.disabled = false;
    els.btnComponentsSkip.disabled = false;
    componentsBusy = false;

    if (!result.ok) {
      toast(friendlyError(result.data, '环境检查失败，请重试。'), 'bad', 5000);
      return;
    }
    renderChecks();
    if (state.checks.ready) {
      if (state.compFrom === 'settings') {
        state.compFrom = 'checks';
        openSettingsScreen();
        toast('可选组件设置已保存。', 'ok');
        return;
      }
      showWelcomeScreen();
    } else {
      state.compFrom = 'checks';
      showScreen('checks');
      renderChecks();
      toast('还有必需项未通过，请先完成配置。', 'warn', 5000);
    }
  }

  /* ------------------------------------------------------------------ *
   * Settings
   * ------------------------------------------------------------------ */

  function resetSettingsCache() {
    state.settings.available = false;
    state.settings.loading = false;
    state.settings.loaded = false;
    state.settings.username = '';
    state.settings.autoLogin = true;
    state.settings.dataDir = '';
    state.settings.version = '';
  }

  function openSettingsScreen() {
    if (!state.user) {
      showScreen('login');
      return;
    }
    clearAlert(els.settingsAlert);
    clearAlert(els.pwAlert);
    if (els.pwForm) els.pwForm.reset();
    if (!state.settings.username) state.settings.username = displayName();
    if (els.autoLoginToggle) els.autoLoginToggle.disabled = true;
    renderSettingsUI();
    showScreen('settings');
    loadSettings();
  }

  function renderSettingsUI() {
    var s = state.settings;
    var username = s.username || displayName();
    if (els.settingsUsername) els.settingsUsername.textContent = username || '—';
    if (els.settingsDataDir) els.settingsDataDir.textContent = s.dataDir || '仅保存在本机';
    if (els.settingsVersion) els.settingsVersion.textContent = s.version ? 'v' + s.version : '—';
    if (els.settingsVersionChip) {
      els.settingsVersionChip.textContent = s.version ? 'Lysmor v' + s.version : 'Lysmor Desktop';
    }
    if (els.autoLoginToggle) {
      els.autoLoginToggle.checked = s.autoLogin !== false;
      els.autoLoginToggle.disabled = !s.available || !!s.loading;
    }
    if (els.autoLoginState) {
      els.autoLoginState.classList.remove('is-ok', 'is-warn');
      if (s.loading) {
        els.autoLoginState.textContent = '正在读取本机设置…';
      } else if (!s.available) {
        els.autoLoginState.textContent = '本机设置接口暂不可用；当前显示的是页面内可用的信息。';
        els.autoLoginState.classList.add('is-warn');
      } else {
        els.autoLoginState.textContent = s.autoLogin
          ? '当前：自动登录（启动后不再询问密码）'
          : '当前：启动时要求密码';
        els.autoLoginState.classList.add('is-ok');
      }
    }
    if (els.sideUser) els.sideUser.textContent = displayName();
    updateSettingsStatuses();
  }

  function updateSettingsStatuses() {
    var configured = !!(state.config && state.config.deepseek_configured);
    var dsItem = findCheck(/deepseek|api.?key|模型/i);
    if (els.deepseekStatusChip) {
      els.deepseekStatusChip.classList.remove('is-ok', 'is-warn');
      if (dsItem && dsItem.ok) {
        els.deepseekStatusChip.textContent = '已配置 · 正常';
        els.deepseekStatusChip.classList.add('is-ok');
      } else if (configured) {
        els.deepseekStatusChip.textContent = '已保存 · 待验证';
        els.deepseekStatusChip.classList.add('is-warn');
      } else {
        els.deepseekStatusChip.textContent = '未配置';
      }
    }
    var abItem = findCheck(/astrbot/i);
    if (els.astrbotStatusChip) {
      els.astrbotStatusChip.classList.remove('is-ok', 'is-warn');
      if (abItem && abItem.ok) {
        els.astrbotStatusChip.textContent = '已连接';
        els.astrbotStatusChip.classList.add('is-ok');
      } else {
        els.astrbotStatusChip.textContent = '可选 · 可跳过';
      }
    }
  }

  async function loadSettings() {
    if (!state.user) {
      showScreen('login');
      return;
    }
    var s = state.settings;
    s.loading = true;
    if (els.autoLoginToggle) els.autoLoginToggle.disabled = true;
    renderSettingsUI();
    var res = await api('/api/settings', { timeout: 12000 });
    s.loading = false;
    if (state.screen !== 'settings') return;
    if (res.ok && res.data && res.data.ok !== false) {
      s.available = true;
      s.loaded = true;
      if (typeof res.data.username === 'string' && res.data.username) {
        s.username = res.data.username;
        if (state.user) state.user.username = res.data.username;
      }
      s.autoLogin = res.data.auto_login !== false;
      s.dataDir = typeof res.data.data_dir === 'string' ? res.data.data_dir : '';
      s.version = typeof res.data.version === 'string' ? res.data.version : '';
      renderSettingsUI();
      return;
    }
    s.available = false;
    renderSettingsUI();
    if (res.status === 401) {
      showAlert(els.settingsAlert, '登录状态已失效，请重新登录。', 'is-warn');
      return;
    }
    showAlert(
      els.settingsAlert,
      '暂时读不到本机设置（设置接口未响应）。已显示页面内可用的信息，修改密码与组件入口仍可尝试。',
      'is-warn'
    );
  }

  async function toggleAutoLogin() {
    if (!els.autoLoginToggle || settingsBusy) return;
    var next = !!els.autoLoginToggle.checked;
    var previous = state.settings.autoLogin;
    if (!state.settings.available) {
      els.autoLoginToggle.checked = previous;
      showAlert(els.settingsAlert, '本机设置接口暂不可用，无法修改自动登录。', 'is-warn');
      return;
    }
    settingsBusy = true;
    els.autoLoginToggle.disabled = true;
    clearAlert(els.settingsAlert);
    var res = await api('/api/settings', {
      method: 'POST',
      body: { auto_login: next },
      timeout: 12000
    });
    settingsBusy = false;
    if (state.screen !== 'settings') return;
    if (res.ok) {
      state.settings.autoLogin = next;
      showAlert(els.settingsAlert, next
        ? '已开启自动登录：下次启动直接进入应用。'
        : '已关闭自动登录：下次启动需要输入密码。', 'is-ok');
      toast(next ? '已开启自动登录。' : '已改为启动时要求密码。', 'ok');
    } else {
      els.autoLoginToggle.checked = previous;
      showAlert(els.settingsAlert, friendlyError(res.data, '保存启动设置失败，请重试。'));
    }
    renderSettingsUI();
  }

  async function submitChangePassword() {
    if (settingsBusy) return;
    clearAlert(els.pwAlert);
    var oldPw = els.oldPassword.value || '';
    var newPw = els.newPassword.value || '';
    var confirmPw = els.confirmPassword.value || '';

    if (!oldPw) {
      showAlert(els.pwAlert, '请输入旧密码。');
      els.oldPassword.focus();
      return;
    }
    if (!newPw) {
      showAlert(els.pwAlert, '请输入新密码。');
      els.newPassword.focus();
      return;
    }
    if (newPw.length < 8) {
      showAlert(els.pwAlert, '为了安全，新密码请至少 8 位。');
      els.newPassword.focus();
      return;
    }
    if (newPw.length > 256) {
      showAlert(els.pwAlert, '新密码不能超过 256 个字符。');
      els.newPassword.focus();
      return;
    }
    if (newPw === oldPw) {
      showAlert(els.pwAlert, '新密码不能和旧密码相同。');
      els.newPassword.focus();
      return;
    }
    if (newPw !== confirmPw) {
      showAlert(els.pwAlert, '两次输入的新密码不一致。');
      els.confirmPassword.focus();
      return;
    }

    settingsBusy = true;
    setLoading(els.btnChangePassword, true);
    var res = await api('/api/auth/change-password', {
      method: 'POST',
      body: { old: oldPw, new: newPw },
      timeout: 30000
    });
    setLoading(els.btnChangePassword, false);
    settingsBusy = false;
    els.oldPassword.value = '';
    els.newPassword.value = '';
    els.confirmPassword.value = '';

    if (!res.ok) {
      showAlert(els.pwAlert, friendlyError(res.data, '修改密码失败，请重试。'));
      return;
    }

    showAlert(els.pwAlert, '已改密，需要重新登录。', 'is-ok');
    toast('密码已修改，请用新密码重新登录。', 'ok', 5000);
    try {
      await api('/api/auth/logout', { method: 'POST', body: {}, timeout: 8000 });
    } catch (err) {
      /* 容错：即使本机服务没有登出接口，也回到登录页。 */
    }
    window.setTimeout(function () {
      if (state.screen !== 'settings') return;
      resetSettingsCache();
      state.user = null;
      state.data = null;
      state.checks = normalizeChecks(null);
      updateLoginHints({ has_account: true });
      showScreen('login');
      if (els.password) els.password.value = '';
      showAlert(els.authAlert, '密码已修改，请用新密码重新登录。', 'is-ok');
    }, 1300);
  }

  function askLogout() {
    openModal({
      kicker: 'ACCOUNT',
      title: '退出登录？',
      body: '退出后需要重新输入密码；本机账号、配置与数据不会被删除。',
      confirmLabel: '退出登录',
      danger: true,
      onConfirm: confirmLogout
    });
  }

  async function confirmLogout(button) {
    setLoading(button, true);
    var res = await api('/api/auth/logout', { method: 'POST', body: {}, timeout: 8000 });
    setLoading(button, false);
    closeModal();
    resetToLogin(
      res.ok ? '已退出登录。' : '本机服务未响应，已清除当前界面登录状态。',
      res.ok ? 'info' : 'warn'
    );
  }

  function resetToLogin(message, kind) {
    resetSettingsCache();
    state.user = null;
    state.data = null;
    state.checks = normalizeChecks(null);
    if (els.oldPassword) els.oldPassword.value = '';
    if (els.newPassword) els.newPassword.value = '';
    if (els.confirmPassword) els.confirmPassword.value = '';
    updateLoginHints({ has_account: true });
    showScreen('login');
    if (message) toast(message, kind || 'info');
  }

  function leaveSettings() {
    if (!state.user) {
      showScreen('login');
      return;
    }
    if (state.checks.ready) {
      showMainScreen();
      return;
    }
    showScreen('checks');
    renderChecks();
  }

  /* ------------------------------------------------------------------ *
   * Welcome / enter app
   * ------------------------------------------------------------------ */

  function showWelcomeScreen() {
    if (!state.checks.ready) {
      showScreen('checks');
      renderChecks();
      return;
    }
    if (els.welcomeUser) els.welcomeUser.textContent = displayName();
    if (els.welcomeChecks) {
      els.welcomeChecks.textContent = '';
      var required = state.checks.items.filter(function (item) { return item.required && item.ok; });
      if (required.length === 0) {
        var fallback = document.createElement('li');
        fallback.innerHTML = iconSvg('check');
        var fallbackText = document.createElement('span');
        fallbackText.textContent = '环境检查全部通过';
        fallback.appendChild(fallbackText);
        els.welcomeChecks.appendChild(fallback);
      } else {
        required.forEach(function (item) {
          var li = document.createElement('li');
          li.innerHTML = iconSvg('check');
          var span = document.createElement('span');
          span.textContent = item.label;
          li.appendChild(span);
          els.welcomeChecks.appendChild(li);
        });
      }
    }
    showScreen('welcome');
  }

  async function enterApp() {
    setLoading(els.btnEnter, true);
    var res = await api('/api/enter', { method: 'POST', body: {}, timeout: 15000 });
    setLoading(els.btnEnter, false);
    if (res.ok) {
      showMainScreen();
      return;
    }
    if (res.status === 409) {
      showScreen('checks');
      renderChecks();
      toast('必需项尚未全部通过，请先完成环境检查。', 'warn', 5000);
      return;
    }
    toast(friendlyError(res.data, '进入应用失败，请重试。'), 'bad', 5000);
  }

  function showMainScreen() {
    state.user = state.user || (state.data && state.data.user) || null;
    if (els.sideUser) els.sideUser.textContent = displayName();
    if (els.userAvatar) els.userAvatar.textContent = avatarLetter();
    setModule(state.module || 'chat', true);
    showScreen('main');
    loadServices(true);
  }

  function escapeHtml(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function renderServices() {
    if (!els.serviceList) return;
    var data = state.services || {};
    var items = data.items || [];
    if (els.wsStatus) {
      var dot = els.wsStatus.querySelector('.status-dot');
      if (dot) {
        dot.classList.remove('is-ok', 'is-bad', 'is-loading');
        dot.classList.add(data.loading ? 'is-loading' : (data.up > 0 ? 'is-ok' : 'is-bad'));
      }
      var text = data.loading ? '正在检查本机服务…' :
        ('本机服务 ' + (data.up || 0) + '/' + (data.total || 0) + ' 在线');
      els.wsStatus.lastChild.textContent = text;
    }
    if (els.serviceNote) {
      els.serviceNote.textContent = data.loading
        ? '正在读取本机服务状态；只读，不启动、不重启、不修改服务。'
        : '只读取本机状态，不启动、不重启、不修改服务。';
    }
    if (!items.length) {
      els.serviceList.innerHTML = '<p class="service-empty">暂未读到服务状态。</p>';
      return;
    }
    els.serviceList.innerHTML = items.map(function (item) {
      return '<div class="service-row ' + (item.ok ? 'is-ok' : 'is-bad') + '">' +
        '<span class="service-dot"></span>' +
        '<span class="service-name">' + escapeHtml(item.name || item.id || '服务') + '</span>' +
        '<span class="service-detail">' + escapeHtml(item.ok ? (item.detail || '在线') : (item.detail || '未连接')) + '</span>' +
        '</div>';
    }).join('');
  }

  async function loadServices(silent) {
    if (!els.serviceList) return;
    state.services.loading = true;
    if (!silent) renderServices();
    else {
      if (els.wsStatus) {
        var dot = els.wsStatus.querySelector('.status-dot');
        if (dot) { dot.classList.remove('is-ok', 'is-bad'); dot.classList.add('is-loading'); }
        els.wsStatus.lastChild.textContent = '正在检查本机服务…';
      }
    }
    var res = await api('/api/services', { timeout: 8000 });
    state.services.loading = false;
    if (res.ok && res.data && Array.isArray(res.data.items)) {
      state.services.items = res.data.items;
      state.services.up = res.data.up || 0;
      state.services.total = res.data.total || res.data.items.length;
    } else {
      state.services.items = [];
      state.services.up = 0;
      state.services.total = 0;
    }
    if (els.servicePanel) els.servicePanel.hidden = false;
    renderServices();
  }

  function setModule(id, silent) {
    var module = MODULES[id];
    if (!module) return;
    state.module = id;
    if (els.sideNav) {
      var buttons = els.sideNav.querySelectorAll('.nav-item');
      Array.prototype.forEach.call(buttons, function (button) {
        var active = button.getAttribute('data-module') === id;
        button.classList.toggle('is-active', active);
        if (active) button.setAttribute('aria-current', 'page');
        else button.removeAttribute('aria-current');
      });
    }
    if (els.moduleKicker) els.moduleKicker.textContent = module.kicker;
    if (els.moduleTitle) els.moduleTitle.textContent = module.title;
    if (els.moduleDesc) els.moduleDesc.textContent = module.desc;
    if (!silent && state.screen === 'main') document.title = 'Lysmor · ' + module.title;
  }

  /* ------------------------------------------------------------------ *
   * External links
   * ------------------------------------------------------------------ */

  function officialUrl(name) {
    return state.links[name] || DEFAULT_LINKS[name] || '';
  }

  async function openOfficial(name) {
    var url = officialUrl(name);
    if (!url) {
      toast('官方链接暂不可用。', 'warn');
      return;
    }
    var res = await api('/api/open', { method: 'POST', body: { name: name }, timeout: 8000 });
    if (res.ok) {
      toast('已在系统浏览器打开官方页面。', 'ok');
      return;
    }
    var copied = await copyText(url);
    toast(copied ? '无法自动打开浏览器，链接已复制：' + url : '无法自动打开浏览器，请手动访问：' + url,
      'warn', 6500);
  }

  async function openExternal(url) {
    var copied = await copyText(url);
    toast(copied ? '链接已复制：' + url : '请手动访问：' + url, 'info', 6000);
  }

  async function copyOfficial(name) {
    var url = officialUrl(name);
    if (!url) return;
    var copied = await copyText(url);
    toast(copied ? '链接已复制：' + url : '复制失败，请手动选择链接。', copied ? 'ok' : 'warn', 5000);
  }

  /* ------------------------------------------------------------------ *
   * Modal
   * ------------------------------------------------------------------ */

  function openModal(options) {
    previousFocus = document.activeElement;
    modalState = options;
    els.modalKicker.textContent = options.kicker || 'CONFIRM';
    els.modalTitle.textContent = options.title || '确认';
    els.modalBody.textContent = options.body || '';
    els.modalConfirm.querySelector('.btn-label').textContent = options.confirmLabel || '确认';
    els.modalConfirm.classList.toggle('btn-danger-solid', options.danger !== false);
    els.modalConfirm.classList.toggle('btn-primary', options.danger === false);
    els.modalConfirm.disabled = false;
    els.modalCancel.disabled = false;
    els.modal.hidden = false;
    window.setTimeout(function () { els.modalCancel.focus(); }, 30);
  }

  function closeModal() {
    if (els.modal.hidden) return;
    els.modal.hidden = true;
    modalState = null;
    if (previousFocus && typeof previousFocus.focus === 'function') {
      try { previousFocus.focus(); } catch (err) { /* ignore */ }
    }
    previousFocus = null;
  }

  async function confirmModal() {
    if (!modalState) return;
    var handler = modalState.onConfirm;
    if (typeof handler === 'function') await handler(els.modalConfirm);
  }

  function trapModalFocus(event) {
    if (els.modal.hidden || event.key !== 'Tab') return;
    var focusable = els.modal.querySelectorAll('button:not([disabled])');
    if (!focusable.length) return;
    var first = focusable[0];
    var last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  /* ------------------------------------------------------------------ *
   * Event wiring
   * ------------------------------------------------------------------ */

  function bindToggle(button, input, labels) {
    if (!button || !input) return;
    button.addEventListener('click', function () {
      var show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      button.setAttribute('aria-pressed', show ? 'true' : 'false');
      button.setAttribute('aria-label', show ? labels[1] : labels[0]);
      var use = button.querySelector('use');
      if (use) use.setAttribute('href', show ? '#i-eye-off' : '#i-eye');
      input.focus();
    });
  }

  function wireEvents() {
    els.authForm.addEventListener('submit', function (event) {
      event.preventDefault();
      submitAuth('login');
    });
    els.btnRegister.addEventListener('click', function () { submitAuth('register'); });
    bindToggle(els.togglePw, els.password, ['显示密码', '隐藏密码']);
    bindToggle(els.toggleDsKey, els.dsKey, ['显示 Key', '隐藏 Key']);

    els.btnAgree.addEventListener('click', agreeConsent);
    els.btnRefuse.addEventListener('click', askRefuse);

    els.btnRecheck.addEventListener('click', runRecheck);
    els.btnChecksNext.addEventListener('click', function () {
      if (!state.checks.allRequiredOk) return;
      openComponentsScreen();
    });

    els.btnDsBack.addEventListener('click', function () {
      if (state.dsFrom === 'settings') {
        state.dsFrom = 'checks';
        openSettingsScreen();
        return;
      }
      showScreen('checks');
      renderChecks();
    });
    els.btnDsSave.addEventListener('click', saveDeepSeek);
    els.btnGetKey.addEventListener('click', function () { openOfficial('deepseek_keys'); });

    els.btnWattOpen.addEventListener('click', function () { openOfficial('watt'); });
    els.btnWattCopy.addEventListener('click', function () { copyOfficial('watt'); });
    els.btnAstrbotOpen.addEventListener('click', function () { openOfficial('astrbot'); });
    els.btnAstrbotTest.addEventListener('click', testAstrbot);
    els.astrbotForm.addEventListener('submit', function (event) {
      event.preventDefault();
      testAstrbot();
    });

    els.btnComponentsBack.addEventListener('click', function () {
      if (state.compFrom === 'settings') {
        state.compFrom = 'checks';
        openSettingsScreen();
        return;
      }
      showScreen('checks');
      renderChecks();
    });
    els.btnComponentsDone.addEventListener('click', finishComponents);
    els.btnComponentsSkip.addEventListener('click', finishComponents);

    els.btnEnter.addEventListener('click', enterApp);

    els.sideNav.addEventListener('click', function (event) {
      var button = event.target.closest ? event.target.closest('.nav-item') : null;
      if (button) setModule(button.getAttribute('data-module'));
    });

    if (els.btnTopSettings) els.btnTopSettings.addEventListener('click', openSettingsScreen);
    if (els.btnRefreshServices) els.btnRefreshServices.addEventListener('click', function () { loadServices(false); });
    if (els.btnSideSettings) els.btnSideSettings.addEventListener('click', openSettingsScreen);
    if (els.autoLoginToggle) els.autoLoginToggle.addEventListener('change', toggleAutoLogin);
    if (els.pwForm) els.pwForm.addEventListener('submit', function (event) {
      event.preventDefault();
      submitChangePassword();
    });
    if (els.btnSettingsDeepseek) els.btnSettingsDeepseek.addEventListener('click', function () {
      openDeepSeekScreen('settings');
    });
    if (els.btnSettingsWatt) els.btnSettingsWatt.addEventListener('click', function () {
      openComponentsScreen('settings');
    });
    if (els.btnSettingsAstrbot) els.btnSettingsAstrbot.addEventListener('click', function () {
      openComponentsScreen('settings');
    });
    if (els.btnSettingsBack) els.btnSettingsBack.addEventListener('click', leaveSettings);
    if (els.btnSettingsLogout) els.btnSettingsLogout.addEventListener('click', askLogout);

    document.addEventListener('click', function (event) {
      var trigger = event.target.closest ? event.target.closest('[data-link]') : null;
      if (trigger) openOfficial(trigger.getAttribute('data-link'));
    });

    els.btnRetry.addEventListener('click', function () {
      var handler = fatalHandler;
      fatalHandler = null;
      if (handler) handler();
      else boot();
    });

    els.modalCancel.addEventListener('click', closeModal);
    els.modalConfirm.addEventListener('click', confirmModal);
    els.modal.addEventListener('click', function (event) {
      if (event.target === els.modal) closeModal();
    });

    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape') {
        if (!els.modal.hidden) {
          event.preventDefault();
          closeModal();
        }
        if (!els.fatal.hidden && fatalHandler) {
          /* 致命错误不因 Esc 消失 */
        }
        return;
      }
      trapModalFocus(event);
    });

    window.addEventListener('offline', function () {
      toast('系统网络已断开。DeepSeek 测试可能需要网络连接。', 'warn', 5000);
    });
  }

  /* ------------------------------------------------------------------ *
   * Start
   * ------------------------------------------------------------------ */

  function init() {
    initEls();
    state.token = readToken();
    state.links = Object.assign({}, DEFAULT_LINKS);
    wireEvents();
    updateLinkLabels();
    boot();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
