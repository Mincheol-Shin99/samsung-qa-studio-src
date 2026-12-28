import os
import shutil
from pathlib import Path

ROOT = Path(r"c:\Users\WW\.gemini\antigravity\scratch")
ELECTRON_DIR = ROOT / "samsung_qa_electron"
BUNDLE_DIR = ELECTRON_DIR / "bundle"
STUDIO_SRC = ROOT / "samsung_qa_studio"
UNIFIED_SRC = ROOT / "samsung_qa_unified"
SUITE_SRC = ROOT / "samsung_qa_suite"

PYTHON_SRC = Path(r"C:\Users\WW\Python311")
PW_SRC = Path(os.path.expandvars(r"%LOCALAPPDATA%\ms-playwright"))
EASYOCR_SRC = Path(os.path.expanduser("~/.EasyOCR"))

def copy_app_code():
    print("[1/4] Copying app_code (Studio + Unified Engine)...")
    app_code_dir = BUNDLE_DIR / "app_code"
    if app_code_dir.exists():
        shutil.rmtree(app_code_dir, ignore_errors=True)
    studio_dst = app_code_dir / "samsung_qa_studio"
    unified_dst = app_code_dir / "samsung_qa_unified"
    studio_dst.mkdir(parents=True, exist_ok=True)
    unified_dst.mkdir(parents=True, exist_ok=True)

    # Copy studio files
    roaming_sb_cfg = Path(os.path.expandvars(r"%APPDATA%\samsung-qa-studio\ssq_data\supabase_config.json"))
    if not (STUDIO_SRC / "supabase_config.json").exists() and roaming_sb_cfg.exists():
        shutil.copy2(roaming_sb_cfg, STUDIO_SRC / "supabase_config.json")

    for fname in [
        "app.py", "auth_manager.py", "stage2_manager.py", "stage3_manager.py", "stage4_manager.py",
        "workspace_manager.py",
        "supabase_schema.sql", "supabase_stage3_schema.sql", "supabase_config.json",
        "scenarios.json", "manifest.json", "ssq_icon.ico", "ssq_icon.png"
    ]:
        src_f = STUDIO_SRC / fname
        if src_f.exists():
            shutil.copy2(src_f, studio_dst / fname)
    if (STUDIO_SRC / "static").exists():
        shutil.copytree(STUDIO_SRC / "static", studio_dst / "static", dirs_exist_ok=True)

    # Copy unified core modules
    core_modules = [
        "unified_main.py", "unified_validator.py", "unified_reporter.py",
        "validator.py", "filter_validator.py", "guide_rules.py", "page_type_auditor.py",
        "jira_client.py", "jira_cloner.py", "jira_clone_cli.py",
        "jira_excel_exporter.py", "assignee_resolver.py", "config_manager.py",
        "multilingual_taxonomy.py", "pf_urls_master.xlsx"
    ]
    for fname in core_modules:
        src_f = UNIFIED_SRC / fname
        if src_f.exists():
            shutil.copy2(src_f, unified_dst / fname)
    if (SUITE_SRC / "reporter.py").exists():
        shutil.copy2(SUITE_SRC / "reporter.py", unified_dst / "reporter.py")

    # Apply portable path & UTF-8 & dynamic port patch ONLY to bundled app.py
    bundled_app = studio_dst / "app.py"
    text = bundled_app.read_text(encoding="utf-8")

    # Ensure UTF-8 encoding at top of app.py before any prints
    utf8_header = """import os
import sys
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
if hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass"""
    text = text.replace("import os\nimport sys", utf8_header, 1)

    old_paths = """# Paths
STUDIO_DIR = Path(__file__).resolve().parent
UNIFIED_DIR = STUDIO_DIR.parent / "samsung_qa_unified"
HISTORY_FILE = STUDIO_DIR / "history.json"
SCENARIOS_FILE = STUDIO_DIR / "scenarios.json"
PYTHON_EXE = sys.executable"""

    new_paths = """# Paths (Portable All-in-One support)
STUDIO_DIR = Path(__file__).resolve().parent
UNIFIED_DIR = Path(os.environ.get("SSQ_UNIFIED_DIR", str(STUDIO_DIR.parent / "samsung_qa_unified")))
DATA_DIR = Path(os.environ.get("SSQ_DATA_DIR", str(STUDIO_DIR)))
DATA_DIR.mkdir(parents=True, exist_ok=True)
REPORTS_BASE_DIR = Path(os.environ.get("SSQ_DATA_DIR", str(UNIFIED_DIR)))
(REPORTS_BASE_DIR / "reports").mkdir(parents=True, exist_ok=True)
HISTORY_FILE = DATA_DIR / "history.json"
SCENARIOS_FILE = DATA_DIR / "scenarios.json"
if not SCENARIOS_FILE.exists() and (STUDIO_DIR / "scenarios.json").exists():
    import shutil as _shutil
    _shutil.copy2(STUDIO_DIR / "scenarios.json", SCENARIOS_FILE)
PYTHON_EXE = sys.executable"""

    assert old_paths in text, "Could not find old_paths in app.py"
    text = text.replace(old_paths, new_paths, 1)

    # Patch reports and cwd references
    text = text.replace('UNIFIED_DIR / "reports"', 'REPORTS_BASE_DIR / "reports"')
    text = text.replace('cwd=str(UNIFIED_DIR)', 'cwd=str(REPORTS_BASE_DIR)')

    # Ensure PYTHONPATH and UTF-8 in subprocess env
    old_env = '        env = os.environ.copy()\n        env["PYTHONUNBUFFERED"] = "1"'
    new_env = '        env = os.environ.copy()\n        env["PYTHONUNBUFFERED"] = "1"\n        env["PYTHONUTF8"] = "1"\n        env["PYTHONIOENCODING"] = "utf-8"\n        env["PYTHONPATH"] = str(UNIFIED_DIR) + os.pathsep + env.get("PYTHONPATH", "")'
    assert old_env in text, "Could not find old_env in app.py"
    text = text.replace(old_env, new_env, 1)

    # Support SSQ_PORT and disable Flask reloader under Electron
    old_port_run = '    port = 8899\n    print(f"🚀 Samsung QA Studio Server started on http://127.0.0.1:{port}")\n    app.run(host="127.0.0.1", port=port, debug=False, threaded=True, use_reloader=True)'
    new_port_run = '    port = int(os.environ.get("SSQ_PORT", 8899))\n    print(f"Samsung QA Studio Server started on http://127.0.0.1:{port}")\n    app.run(host="127.0.0.1", port=port, debug=False, threaded=True, use_reloader=(os.environ.get("SSQ_DATA_DIR") is None))'
    assert old_port_run in text, "Could not find old_port_run in app.py"
    text = text.replace(old_port_run, new_port_run, 1)

    bundled_app.write_text(text, encoding="utf-8")
    print("  -> app_code copied and patched successfully.")

def copy_python_runtime():
    print("[2/4] Copying Python 3.11 runtime & libraries...")
    py_dst = BUNDLE_DIR / "python"
    if not py_dst.exists():
        def ignore_patterns(src, names):
            ignored = []
            src_low = src.lower()
            for n in names:
                nl = n.lower()
                if nl == "__pycache__" or nl.endswith(".pyc"):
                    ignored.append(n)
                elif "site-packages" in src_low and nl in ("pip", "setuptools", "wheel", "tests", "test"):
                    ignored.append(n)
                elif nl in ("doc", "docs", "tcl", "tk", "tkinter", "idlelib", "ensurepip", "venv", "lib2to3"):
                    ignored.append(n)
            return ignored
        shutil.copytree(PYTHON_SRC, py_dst, ignore=ignore_patterns, dirs_exist_ok=True)
        print("  -> Python runtime copied successfully.")
    else:
        print("  -> bundle/python already exists.")

    # Ensure VC++ runtime DLLs are bundled directly next to python.exe
    sys32 = Path(r"C:\Windows\System32")
    for dll in ["msvcp140.dll", "msvcp140_1.dll", "concrt140.dll", "vcruntime140.dll", "vcruntime140_1.dll"]:
        src_dll = sys32 / dll
        dst_dll = py_dst / dll
        if src_dll.exists() and not dst_dll.exists():
            shutil.copy2(src_dll, dst_dll)
            print(f"  -> Copied runtime DLL: {dll}")

def copy_playwright():
    print("[3/4] Copying Playwright Chromium 1228 + Headless Shell + ffmpeg...")
    pw_dst = BUNDLE_DIR / "playwright"
    if pw_dst.exists():
        print("  -> bundle/playwright already exists, skipping copy.")
        return
    pw_dst.mkdir(parents=True, exist_ok=True)
    needed = ["chromium-1228", "chromium_headless_shell-1228", "ffmpeg-1011", ".links"]
    for item in needed:
        src_item = PW_SRC / item
        if src_item.exists():
            shutil.copytree(src_item, pw_dst / item, dirs_exist_ok=True)
            print(f"  -> Copied {item}")

def copy_easyocr():
    print("[4/4] Copying EasyOCR models...")
    ocr_dst = BUNDLE_DIR / "easyocr"
    ocr_dst.mkdir(parents=True, exist_ok=True)
    if EASYOCR_SRC.exists():
        shutil.copytree(EASYOCR_SRC, ocr_dst, dirs_exist_ok=True)
        print("  -> Copied EasyOCR models.")

if __name__ == "__main__":
    BUNDLE_DIR.mkdir(parents=True, exist_ok=True)
    copy_app_code()
    copy_python_runtime()
    copy_playwright()
    copy_easyocr()
    print("ALL BUNDLE ASSETS PREPARED SUCCESSFULLY!")
