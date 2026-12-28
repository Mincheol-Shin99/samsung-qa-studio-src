const { app, BrowserWindow, Menu, dialog, shell } = require('electron');
const { autoUpdater } = require('electron-updater');
const path = require('path');
const http = require('http');
const net = require('net');
const { spawn, execSync } = require('child_process');
const fs = require('fs');

let mainWindow = null;
let pyProcess = null;
let isManualUpdateCheck = false;
let activePort = 8899;
let serverUrl = `http://127.0.0.1:${activePort}`;
let backendLogPath = null;

autoUpdater.autoDownload = false;
autoUpdater.autoInstallOnAppQuit = true;

function getBundleBaseDir() {
  if (app.isPackaged) {
    return path.join(process.resourcesPath, 'bundle');
  }
  return path.join(__dirname, 'bundle');
}

function getBackendPaths() {
  const bundleDir = getBundleBaseDir();
  const dataDir = path.join(app.getPath('userData'), 'ssq_data');
  const bundledPy = path.join(bundleDir, 'python', 'python.exe');
  const bundledApp = path.join(bundleDir, 'app_code', 'samsung_qa_studio', 'app.py');
  const bundledUnified = path.join(bundleDir, 'app_code', 'samsung_qa_unified');
  const hotpatchApp = path.join(dataDir, 'hotpatch', 'app_code', 'samsung_qa_studio', 'app.py');
  const hotpatchUnified = path.join(dataDir, 'hotpatch', 'app_code', 'samsung_qa_unified');
  const bundledPw = path.join(bundleDir, 'playwright');
  const bundledOcr = path.join(bundleDir, 'easyocr');

  if (fs.existsSync(bundledPy) && fs.existsSync(bundledApp)) {
    const useHotpatch = fs.existsSync(hotpatchApp) && fs.existsSync(hotpatchUnified);
    const activeApp = useHotpatch ? hotpatchApp : bundledApp;
    const activeUnified = useHotpatch ? hotpatchUnified : bundledUnified;
    return {
      isBundled: true,
      pyDir: path.join(bundleDir, 'python'),
      pyExe: bundledPy,
      appPy: activeApp,
      studioDir: path.dirname(activeApp),
      unifiedDir: activeUnified,
      pwDir: bundledPw,
      ocrDir: bundledOcr,
      dataDir: dataDir
    };
  }

  return {
    isBundled: false,
    pyDir: 'C:\\Users\\WW\\Python311',
    pyExe: fs.existsSync('C:\\Users\\WW\\Python311\\python.exe')
      ? 'C:\\Users\\WW\\Python311\\python.exe'
      : 'python',
    appPy: 'c:\\Users\\WW\\.gemini\\antigravity\\scratch\\samsung_qa_studio\\app.py',
    studioDir: 'c:\\Users\\WW\\.gemini\\antigravity\\scratch\\samsung_qa_studio',
    unifiedDir: 'c:\\Users\\WW\\.gemini\\antigravity\\scratch\\samsung_qa_unified',
    pwDir: null,
    ocrDir: null,
    dataDir: path.join(app.getPath('userData'), 'ssq_data')
  };
}

function isPortFree(port) {
  return new Promise((resolve) => {
    const tester = net.createServer()
      .once('error', () => resolve(false))
      .once('listening', () => tester.close(() => resolve(true)))
      .listen(port, '127.0.0.1');
  });
}

async function findFreePort(preferredList = [8899, 18899, 18900, 18901, 18902, 28899]) {
  for (const p of preferredList) {
    if (await isPortFree(p)) {
      return p;
    }
  }
  return 28900;
}

function checkServerReady(url, timeoutMs = 40000) {
  const startTime = Date.now();
  return new Promise((resolve) => {
    const interval = setInterval(() => {
      if (pyProcess && pyProcess.exitCode !== null) {
        clearInterval(interval);
        resolve(false);
        return;
      }
      http.get(`${url}/api/status`, (res) => {
        if (res.statusCode >= 200 && res.statusCode < 400) {
          clearInterval(interval);
          resolve(true);
        }
      }).on('error', () => {
        if (Date.now() - startTime > timeoutMs) {
          clearInterval(interval);
          resolve(false);
        }
      });
    }, 350);
  });
}

async function startBackendServer() {
  const cfg = getBackendPaths();
  if (!fs.existsSync(cfg.dataDir)) {
    fs.mkdirSync(cfg.dataDir, { recursive: true });
  }
  backendLogPath = path.join(cfg.dataDir, 'backend.log');

  // If running in non-bundled dev mode and 8899 is already alive, reuse it
  if (!cfg.isBundled && !(await isPortFree(8899))) {
    activePort = 8899;
    serverUrl = `http://127.0.0.1:${activePort}`;
    return true;
  }

  activePort = await findFreePort();
  serverUrl = `http://127.0.0.1:${activePort}`;

  const env = Object.assign({}, process.env);
  env.PYTHONUNBUFFERED = '1';
  env.PYTHONUTF8 = '1';
  env.PYTHONIOENCODING = 'utf-8';
  env.SSQ_PORT = String(activePort);

  if (cfg.isBundled) {
    env.PYTHONHOME = cfg.pyDir;
    env.PATH = `${cfg.pyDir}${path.delimiter}${path.join(cfg.pyDir, 'DLLs')}${path.delimiter}${env.PATH || ''}`;
    env.SSQ_DATA_DIR = cfg.dataDir;
    env.SSQ_UNIFIED_DIR = cfg.unifiedDir;
    env.PLAYWRIGHT_BROWSERS_PATH = cfg.pwDir;
    env.EASYOCR_MODULE_PATH = cfg.ocrDir;
    env.PYTHONPATH = `${cfg.unifiedDir}${path.delimiter}${cfg.studioDir}`;
  }

  let outFd = 'ignore';
  try {
    outFd = fs.openSync(backendLogPath, 'w');
  } catch (e) {
    outFd = 'ignore';
  }

  try {
    pyProcess = spawn(cfg.pyExe, ['-u', cfg.appPy], {
      cwd: cfg.studioDir,
      env: env,
      detached: false,
      stdio: ['ignore', outFd, outFd],
      windowsHide: true
    });

    pyProcess.on('error', (err) => {
      console.error('[Electron] Failed to spawn Python backend:', err);
    });

    return await checkServerReady(serverUrl, 40000);
  } catch (err) {
    console.error('[Electron] Spawn error:', err);
    return false;
  }
}

function buildSplashHtml() {
  return `data:text/html;charset=utf-8,${encodeURIComponent(`
    <!DOCTYPE html>
    <html>
    <head>
      <meta charset="utf-8">
      <style>
        body {
          margin: 0; background: #0b1120; color: #f8fafc;
          font-family: 'Segoe UI', sans-serif;
          display: flex; flex-direction: column;
          align-items: center; justify-content: center; height: 100vh;
        }
        .logo { font-size: 28px; font-weight: 700; color: #38bdf8; margin-bottom: 12px; }
        .sub { font-size: 14px; color: #94a3b8; margin-bottom: 24px; }
        .spinner {
          width: 36px; height: 36px; border: 3px solid rgba(56,189,248,0.2);
          border-top-color: #38bdf8; border-radius: 50%;
          animation: spin 0.9s linear infinite;
        }
        @keyframes spin { to { transform: rotate(360deg); } }
      </style>
    </head>
    <body>
      <div class="logo">Samsung QA Studio</div>
      <div class="sub">검증 엔진 및 브라우저 환경을 초기화하고 있습니다...</div>
      <div class="spinner"></div>
    </body>
    </html>
  `)}`;
}

function createMenu() {
  const template = [
    {
      label: '파일',
      submenu: [
        { label: '새로고침', accelerator: 'CmdOrCtrl+R', click: () => mainWindow && mainWindow.reload() },
        { type: 'separator' },
        { label: '종료', accelerator: 'Alt+F4', role: 'quit' }
      ]
    },
    {
      label: '도움말',
      submenu: [
        {
          label: '업데이트 확인...',
          click: () => {
            isManualUpdateCheck = true;
            autoUpdater.checkForUpdates().catch((err) => {
              isManualUpdateCheck = false;
              dialog.showMessageBox(mainWindow, {
                type: 'info',
                title: '업데이트 확인',
                message: `현재 최신 버전(v${app.getVersion()})입니다.\n(업데이트 서버 상태: ${err ? err.message : '확인 불가'})`
              });
            });
          }
        },
        {
          label: '데이터 및 로그 폴더 열기',
          click: () => {
            const d = path.join(app.getPath('userData'), 'ssq_data');
            if (!fs.existsSync(d)) fs.mkdirSync(d, { recursive: true });
            shell.openPath(d);
          }
        },
        { type: 'separator' },
        {
          label: `Samsung QA Studio 정보 (v${app.getVersion()})`,
          click: () => {
            dialog.showMessageBox(mainWindow, {
              type: 'info',
              title: 'Samsung QA Studio 정보',
              message: `Samsung QA Studio v${app.getVersion()}\n\nSamsung Dotcom 통합 QA 자동화 데스크톱 애플리케이션\n(All-in-One Standalone + GitHub Auto-Updater)`
            });
          }
        }
      ]
    }
  ];
  Menu.setApplicationMenu(null);
}

function setupAutoUpdater() {
  autoUpdater.on('update-available', (info) => {
    isManualUpdateCheck = false;
    dialog.showMessageBox(mainWindow, {
      type: 'info',
      title: '새 버전 업데이트 발견',
      message: `새로운 버전(v${info.version})이 출시되었습니다.\n지금 백그라운드에서 다운로드하시겠습니까?`,
      buttons: ['업데이트 다운로드', '나중에']
    }).then((res) => {
      if (res.response === 0) {
        autoUpdater.downloadUpdate();
      }
    });
  });

  autoUpdater.on('update-not-available', () => {
    if (isManualUpdateCheck) {
      isManualUpdateCheck = false;
      dialog.showMessageBox(mainWindow, {
        type: 'info',
        title: '업데이트 확인',
        message: `현재 설치된 버전(v${app.getVersion()})이 최신 버전입니다.`
      });
    }
  });

  autoUpdater.on('update-downloaded', () => {
    dialog.showMessageBox(mainWindow, {
      type: 'question',
      title: '업데이트 설치 준비 완료',
      message: '새 버전 다운로드가 완료되었습니다.\n지금 앱을 재시작하여 업데이트를 적용하시겠습니까?',
      buttons: ['지금 재시작 및 설치', '종료 시 설치']
    }).then((res) => {
      if (res.response === 0) {
        autoUpdater.quitAndInstall();
      }
    });
  });

  autoUpdater.on('error', (err) => {
    console.log('[AutoUpdater] Info:', err ? err.message : err);
    if (isManualUpdateCheck) {
      isManualUpdateCheck = false;
      dialog.showMessageBox(mainWindow, {
        type: 'info',
        title: '업데이트 확인',
        message: `현재 버전: v${app.getVersion()}\n업데이트 서버 연결 중 오류가 발생했습니다.\n(${err ? err.message : '네트워크 확인 필요'})`
      });
    }
  });
}

function createWindow() {
  const iconPath = path.join(__dirname, 'icon.png');
  mainWindow = new BrowserWindow({
    width: 1580,
    height: 980,
    minWidth: 1200,
    minHeight: 780,
    title: 'Samsung QA Studio',
    icon: fs.existsSync(iconPath) ? iconPath : undefined,
    backgroundColor: '#111318',
    autoHideMenuBar: true,
    titleBarStyle: 'hidden',
    titleBarOverlay: {
      color: '#14171d',
      symbolColor: '#9ca3af',
      height: 38
    },
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true
    }
  });

  // Open external links (samsung.com live URLs, Jira, target="_blank") in user's default browser
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url && (url.startsWith('http://') || url.startsWith('https://'))) {
      shell.openExternal(url);
    }
    return { action: 'deny' };
  });

  mainWindow.webContents.on('will-navigate', (event, url) => {
    if (url && (url.startsWith('http://') || url.startsWith('https://')) && !url.startsWith(serverUrl)) {
      event.preventDefault();
      shell.openExternal(url);
    }
  });

  mainWindow.setMenuBarVisibility(false);
  mainWindow.webContents.on('before-input-event', (event, input) => {
    if ((input.control || input.meta) && input.key.toLowerCase() === 'r') {
      mainWindow.reload();
      event.preventDefault();
    } else if (input.key === 'F5') {
      mainWindow.reload();
      event.preventDefault();
    }
  });

  mainWindow.loadURL(buildSplashHtml());

  mainWindow.on('closed', () => {
    mainWindow = null;
  });
}

app.whenReady().then(async () => {
  createMenu();
  createWindow();
  setupAutoUpdater();

  const ready = await startBackendServer();
  if (mainWindow) {
    if (ready) {
      mainWindow.webContents.once('did-finish-load', () => {
        try {
          if (mainWindow && mainWindow.webContents) {
            if (mainWindow.webContents.navigationHistory && mainWindow.webContents.navigationHistory.clear) {
              mainWindow.webContents.navigationHistory.clear();
            } else if (mainWindow.webContents.clearHistory) {
              mainWindow.webContents.clearHistory();
            }
          }
        } catch (e) {}
      });
      mainWindow.loadURL(serverUrl);
    } else {
      let errDetail = '';
      try {
        if (backendLogPath && fs.existsSync(backendLogPath)) {
          const logTxt = fs.readFileSync(backendLogPath, 'utf-8').trim();
          const lines = logTxt.split('\n');
          errDetail = '\n\n[로그 상세]\n' + lines.slice(-10).join('\n');
        }
      } catch (e) {}
      dialog.showErrorBox('서버 시작 실패', `내부 QA 엔진 서버를 시작하지 못했습니다. (포트 ${activePort})${errDetail}`);
    }
  }

  if (app.isPackaged) {
    setTimeout(() => {
      autoUpdater.checkForUpdates().catch(() => {});
    }, 3000);
  }

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createWindow();
    }
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit();
  }
});

app.on('will-quit', () => {
  if (pyProcess && pyProcess.pid) {
    console.log('[Electron] Terminating Python backend process tree:', pyProcess.pid);
    try {
      if (process.platform === 'win32') {
        execSync(`taskkill /pid ${pyProcess.pid} /T /F`, { stdio: 'ignore' });
      } else {
        pyProcess.kill('SIGTERM');
      }
    } catch (e) {}
    pyProcess = null;
  }
  // Clean up any orphaned headless Chromium shells spawned during interrupted batch runs
  if (process.platform === 'win32') {
    try {
      execSync('taskkill /IM chrome-headless-shell.exe /F', { stdio: 'ignore' });
    } catch (e) {}
  }
});
