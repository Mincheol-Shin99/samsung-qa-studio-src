# Samsung QA Studio (Source Code)

Samsung.com 통합 QA 자동화 스튜디오 및 검증 엔진 소스 코드 저장소입니다.

## 폴더 구조

- `samsung_qa_unified/` — Playwright 기반 QA 검증 엔진 (`validator.py`, `page_type_auditor.py`, `unified_main.py`, `unified_validator.py`, `unified_reporter.py`, `filter_validator.py`, `guide_rules.py`, `jira_*` 등)
- `samsung_qa_studio/` — Flask 웹 대시보드/워크벤치 서버 및 UI (`app.py`, `workspace_manager.py`, `auth_manager.py`, `stage2~4_manager.py`, `static/`)
- `samsung_qa_electron/` — Electron 데스크톱 앱 패키징 및 자동 업데이트 빌드 스크립트 (`main.js`, `package.json`, `prepare_bundle.py`, `release_build.bat`)

## 민감/빌드 파일 안내

- `supabase_config.json`, `history.json`, `scenarios.json`, `bundle/`, `dist/`, `node_modules/`, `reports/` 등은 `.gitignore`로 제외되어 있습니다.
- 설치 파일(`.exe`) 배포 및 자동 업데이트 Releases는 `Mincheol-Shin99/samsung-qa-studio` 저장소에서 관리합니다.
