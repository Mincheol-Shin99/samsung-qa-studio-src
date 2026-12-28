"""
Samsung Dotcom QA Jira Ticket Assistant - Web Application (web_app.py)
Provides a modern browser-based GUI supporting:
- Source Jira ticket preview (Read-Only)
- Target URL country detection & working-day due date calculation
- Direct Ctrl+V clipboard image paste & drag-and-drop
- Excel simulation export (.xlsx) or live Jira ticket clone
- Per-user settings (Tester name, PAT token)
- Accessible by other team members via local network IP (e.g. http://192.168.x.x:5000)
"""

import base64
import json
import os
import re
import socket
import sys
import threading
import time
import webbrowser
from datetime import datetime
from typing import Dict, List, Optional

from flask import Flask, jsonify, render_template_string, request, send_file

import logging
from config_manager import load_config, save_config
from jira_cloner import (
    SamsungJiraCloner,
    calculate_working_due_date,
    extract_country_from_url,
)
from jira_excel_exporter import export_cloned_ticket_to_excel

# Suppress 2-second polling noise from console output so user only sees important actions
class SuppressPollingFilter(logging.Filter):
    def filter(self, record):
        msg = record.getMessage()
        return "/api/alcapture/recent" not in msg and "/api/calc_due" not in msg

logging.getLogger("werkzeug").addFilter(SuppressPollingFilter())

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 32 * 1024 * 1024  # 32MB max upload

HTML_TEMPLATE = r"""
<!DOCTYPE html>
<html lang="ko">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Samsung QA Ticket Assistant</title>
    <link href="https://fonts.googleapis.com/css2?family=Pretendard:wght@400;500;600;700&display=swap" rel="stylesheet">
    <style>
        :root {
            --primary: #0c4da2;
            --primary-hover: #083777;
            --secondary: #2b6cb0;
            --bg: #f4f6fa;
            --card-bg: #ffffff;
            --text-dark: #1a202c;
            --text-muted: #718096;
            --border: #e2e8f0;
            --success: #38a169;
            --danger: #e53e3e;
            --radius: 12px;
        }
        * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Pretendard', sans-serif; }
        body { background: var(--bg); color: var(--text-dark); padding: 24px 16px; }
        .container { max-width: 900px; margin: 0 auto; }
        
        /* Header */
        .header {
            background: linear-gradient(135deg, #0c4da2 0%, #1a365d 100%);
            color: #fff;
            padding: 24px 28px;
            border-radius: var(--radius);
            box-shadow: 0 4px 12px rgba(12, 77, 162, 0.15);
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 24px;
        }
        .header h1 { font-size: 22px; font-weight: 700; letter-spacing: -0.5px; }
        .header p { font-size: 13px; color: #cbd5e0; margin-top: 4px; }
        .user-badge {
            background: rgba(255, 255, 255, 0.15);
            padding: 8px 14px;
            border-radius: 20px;
            font-size: 13px;
            display: flex;
            align-items: center;
            gap: 8px;
            cursor: pointer;
            transition: all 0.2s;
        }
        .user-badge:hover { background: rgba(255, 255, 255, 0.25); }

        /* Card Section */
        .card {
            background: var(--card-bg);
            border-radius: var(--radius);
            padding: 24px;
            margin-bottom: 20px;
            box-shadow: 0 2px 8px rgba(0,0,0,0.04);
            border: 1px solid var(--border);
        }
        .card-title {
            font-size: 16px;
            font-weight: 700;
            margin-bottom: 16px;
            display: flex;
            align-items: center;
            gap: 8px;
            color: var(--primary);
        }

        /* Form Controls */
        .form-group { margin-bottom: 16px; }
        .form-label { display: block; font-size: 13px; font-weight: 600; margin-bottom: 6px; color: #4a5568; }
        .form-input {
            width: 100%;
            padding: 10px 14px;
            border: 1px solid var(--border);
            border-radius: 8px;
            font-size: 14px;
            transition: border-color 0.2s;
            outline: none;
        }
        .form-input:focus { border-color: var(--primary); box-shadow: 0 0 0 3px rgba(12, 77, 162, 0.1); }
        .input-row { display: flex; gap: 10px; }
        
        .btn {
            padding: 10px 18px;
            border-radius: 8px;
            font-size: 14px;
            font-weight: 600;
            border: none;
            cursor: pointer;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            gap: 6px;
            transition: all 0.2s;
        }
        .btn-primary { background: var(--primary); color: #fff; }
        .btn-primary:hover { background: var(--primary-hover); }
        .btn-secondary { background: #edf2f7; color: #4a5568; }
        .btn-secondary:hover { background: #e2e8f0; }

        /* Ticket Preview Box */
        .preview-box {
            background: #f8fafc;
            border: 1px dashed var(--border);
            border-radius: 8px;
            padding: 14px;
            margin-top: 10px;
            font-size: 13px;
            display: none;
        }
        .preview-tag {
            display: inline-block;
            background: #ebf8ff;
            color: #2b6cb0;
            padding: 2px 8px;
            border-radius: 4px;
            font-size: 12px;
            font-weight: 600;
            margin-right: 6px;
        }

        /* Capture Drop Zones */
        .capture-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-top: 10px; }
        @media (max-width: 650px) { .capture-grid { grid-template-columns: 1fr; } }
        
        .dropzone {
            border: 2px dashed #cbd5e0;
            border-radius: 10px;
            padding: 20px 12px;
            text-align: center;
            background: #f8fafc;
            cursor: pointer;
            transition: all 0.2s;
            position: relative;
            min-height: 180px;
            display: flex;
            flex-direction: column;
            justify-content: center;
            align-items: center;
        }
        .dropzone:hover, .dropzone.dragover, .dropzone:focus {
            border-color: var(--primary);
            background: #ebf8ff;
            outline: none;
        }
        .dropzone-icon { font-size: 28px; margin-bottom: 8px; }
        .dropzone-title { font-size: 14px; font-weight: 700; color: #2d3748; margin-bottom: 4px; }
        .dropzone-desc { font-size: 11px; color: var(--text-muted); line-height: 1.4; }
        .preview-img {
            max-width: 100%;
            max-height: 150px;
            border-radius: 6px;
            object-fit: contain;
            display: none;
        }
        .remove-img-btn {
            position: absolute;
            top: 8px;
            right: 8px;
            background: rgba(0,0,0,0.6);
            color: #fff;
            border: none;
            border-radius: 50%;
            width: 22px;
            height: 22px;
            font-size: 12px;
            cursor: pointer;
            display: none;
        }

        /* Mode Selector */
        .mode-selector {
            display: flex;
            gap: 12px;
            margin-bottom: 20px;
        }
        .mode-option {
            flex: 1;
            border: 2px solid var(--border);
            border-radius: 10px;
            padding: 16px;
            cursor: pointer;
            transition: all 0.2s;
            display: flex;
            align-items: flex-start;
            gap: 12px;
        }
        .mode-option.active {
            border-color: var(--primary);
            background: #ebf8ff;
        }
        .mode-option input { margin-top: 3px; }
        .mode-title { font-size: 14px; font-weight: 700; color: #2d3748; }
        .mode-desc { font-size: 12px; color: var(--text-muted); margin-top: 3px; }

        /* Execute Button */
        .btn-run {
            width: 100%;
            padding: 16px;
            font-size: 16px;
            font-weight: 700;
            background: linear-gradient(135deg, #0c4da2 0%, #2b6cb0 100%);
            color: #fff;
            border-radius: 10px;
            box-shadow: 0 4px 14px rgba(12, 77, 162, 0.25);
        }
        .btn-run:hover { opacity: 0.95; }
        .btn-run:disabled { background: #a0aec0; cursor: not-allowed; box-shadow: none; }

        /* Result Banner */
        .result-box {
            margin-top: 20px;
            padding: 18px;
            border-radius: 10px;
            display: none;
            font-size: 14px;
            line-height: 1.6;
        }
        .result-box.success { background: #f0fff4; border: 1px solid #9ae6b4; color: #22543d; }
        .result-box.error { background: #fff5f5; border: 1px solid #feb2b2; color: #742a2a; }

        /* Modal */
        .modal-overlay {
            position: fixed;
            top: 0; left: 0; width: 100%; height: 100%;
            background: rgba(0,0,0,0.5);
            display: none;
            align-items: center;
            justify-content: center;
            z-index: 1000;
        }
        .modal {
            background: #fff;
            width: 90%;
            max-width: 480px;
            padding: 24px;
            border-radius: 12px;
            box-shadow: 0 10px 25px rgba(0,0,0,0.15);
        }
        .modal-title { font-size: 18px; font-weight: 700; margin-bottom: 16px; color: var(--primary); }
    </style>
</head>
<body>
    <div class="container">
        <!-- Header -->
        <div class="header">
            <div>
                <h1>Samsung Dotcom QA Assistant</h1>
                <p>지라 티켓 자동 클론 및 엑셀 시뮬레이션 통합 도구</p>
            </div>
            <div class="user-badge" onclick="openConfigModal()">
                <span>👤</span>
                <span id="currentTesterName">{{ config.tester_name }}</span>
                <span style="font-size: 10px; opacity: 0.8;">▼ 설정</span>
            </div>
        </div>

        <!-- Card 1: 원본 티켓 -->
        <div class="card">
            <div class="card-title"><span>📋</span> [1단계] 클론 기준 원본 지라 티켓</div>
            <div class="form-group">
                <label class="form-label">원본 티켓 번호 또는 URL</label>
                <div class="input-row">
                    <input type="text" id="sourceKey" class="form-input" placeholder="예: WSC20200086-59511" value="WSC20200086-59511">
                    <button class="btn btn-secondary" onclick="fetchSourceInfo()">조회</button>
                </div>
            </div>
            <div id="sourcePreview" class="preview-box">
                <div><span class="preview-tag" id="prevKey"></span> <strong id="prevSummary"></strong></div>
                <div style="margin-top: 6px; color: #4a5568;">
                    컴포넌트: <strong id="prevComp"></strong> | 우선순위: <strong id="prevSev"></strong> | 페이지타입: <strong id="prevPt"></strong>
                </div>
            </div>
        </div>

        <!-- Card 2: 대상 URL -->
        <div class="card">
            <div class="card-title"><span>🌐</span> [2단계] 신규 검증 대상 페이지</div>
            <div class="form-group">
                <label class="form-label">검증 대상 페이지 URL</label>
                <input type="text" id="targetUrl" class="form-input" placeholder="예: https://www.samsung.com/mm/monitors/..." oninput="autoDetectCountry()">
            </div>
            <div style="display: grid; grid-template-columns: 1fr 1.6fr 1fr 1fr; gap: 12px; margin-top: 10px;">
                <div>
                    <label class="form-label">자동 추출 국가 (Site)</label>
                    <input type="text" id="siteCode" class="form-input" readonly placeholder="자동 입력">
                </div>
                <div>
                    <label class="form-label">담당자 (Assignee 자동 매칭)</label>
                    <input type="text" id="assigneeField" class="form-input" readonly placeholder="지라 어싸인 자동 매칭" style="font-weight:600; color:#0c4da2; background:#f0f4f8;">
                </div>
                <div>
                    <label class="form-label">심각도 (Severity)</label>
                    <select id="severitySelect" class="form-input" onchange="updateDueDate()">
                        <option value="Low">Low (+10영업일)</option>
                        <option value="Medium" selected>Medium (+5영업일)</option>
                        <option value="High">High (+2영업일)</option>
                        <option value="Critical">Critical (+1영업일)</option>
                    </select>
                </div>
                <div>
                    <label class="form-label">자동 계산 마감일 (Due Date)</label>
                    <input type="text" id="dueDate" class="form-input" readonly placeholder="자동 계산">
                </div>
            </div>
        </div>

        <!-- Card 3: 캡처 이미지 -->
        <div class="card">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; flex-wrap: wrap; gap: 8px;">
                <div class="card-title" style="margin-bottom: 0;"><span>📸</span> [3단계] 이슈 캡처 이미지 첨부 (알캡처 자동 감지 지원)</div>
                <div style="display: flex; gap: 8px;">
                    <button class="btn btn-secondary" onclick="openAlcaptureFolder()" style="font-size: 12px; padding: 6px 12px; background: #edf2f7; color: #2d3748; border: 1px solid var(--border);">
                        📂 알캡처 저장 폴더 열기
                    </button>
                    <button class="btn btn-secondary" onclick="loadRecentCaptures(true)" style="font-size: 12px; padding: 6px 12px; background: #e2e8f0; color: #2d3748;">
                        🔄 최신 사진 불러오기
                    </button>
                </div>
            </div>
            <div style="display: flex; justify-content: space-between; align-items: center; background: #ebf8ff; padding: 8px 12px; border-radius: 8px; margin-bottom: 12px; font-size: 12px; border: 1px solid #bee3f8;">
                <div id="alcaptureStatus" style="color: #2b6cb0;">
                    📁 <strong>알캡처 자동 저장 폴더:</strong> <span style="font-family: monospace;">alcapture_inbox</span> (캡처 시 즉시 자동 로드)
                </div>
                <label style="display: flex; align-items: center; gap: 6px; cursor: pointer; font-weight: 600; color: #2d3748;">
                    <input type="checkbox" id="autoWatchCheck" checked onchange="toggleAutoWatch(this.checked)">
                    ⚡ 실시간 자동 감지
                </label>
            </div>
            <p style="font-size: 12px; color: var(--text-muted); margin-bottom: 12px;">
                💡 <strong>알캡처(또는 캡처 도구)</strong>로 화면을 캡처하여 저장 폴더에 넣기만 하면 순서대로 자동 등록됩니다.<br>
                (박스를 클릭하고 <strong>Ctrl + V</strong> 로 직접 붙여넣거나 파일 드래그 앤 드롭도 가능합니다!)
            </p>
            <div class="capture-grid">
                <!-- Dropzone 1 -->
                <div id="dropzone1" class="dropzone" tabindex="0" onclick="triggerFileInput(1)" onpaste="handlePaste(event, 1)">
                    <button class="remove-img-btn" id="rmBtn1" onclick="removeImage(event, 1)">✕</button>
                    <div id="dzPrompt1">
                        <div class="dropzone-icon">🎯</div>
                        <div class="dropzone-title">1번째 캡처: 결함 발생 위치 / 버튼</div>
                        <div class="dropzone-desc">알캡처 자동 로드 또는 클릭 후 <strong>Ctrl + V</strong></div>
                    </div>
                    <img id="imgPreview1" class="preview-img" alt="미리보기 1">
                    <input type="file" id="fileInput1" accept="image/*" style="display: none;" onchange="handleFileSelect(event, 1)">
                </div>

                <!-- Dropzone 2 -->
                <div id="dropzone2" class="dropzone" tabindex="0" onclick="triggerFileInput(2)" onpaste="handlePaste(event, 2)">
                    <button class="remove-img-btn" id="rmBtn2" onclick="removeImage(event, 2)">✕</button>
                    <div id="dzPrompt2">
                        <div class="dropzone-icon">🚀</div>
                        <div class="dropzone-title">2번째 캡처: 랜딩 화면 / 이동 결과</div>
                        <div class="dropzone-desc">알캡처 자동 로드 또는 클릭 후 <strong>Ctrl + V</strong> (선택)</div>
                    </div>
                    <img id="imgPreview2" class="preview-img" alt="미리보기 2">
                    <input type="file" id="fileInput2" accept="image/*" style="display: none;" onchange="handleFileSelect(event, 2)">
                </div>
            </div>
        </div>

        <!-- Card 4: 모드 선택 & 실행 -->
        <div class="card">
            <div class="card-title"><span>⚙️</span> [4단계] 실행 방식 선택</div>
            <div class="mode-selector">
                <div class="mode-option active" id="modeOpt1" onclick="selectMode('excel')">
                    <input type="radio" name="runMode" id="modeExcel" value="excel" checked>
                    <div>
                        <div class="mode-title">📊 엑셀 가상 시뮬레이션 (안전/권장)</div>
                        <div class="mode-desc">Jira에 실티켓을 생성하지 않고, 결과와 썸네일을 엑셀(.xlsx) 파일로 즉시 다운로드하여 검증합니다.</div>
                    </div>
                </div>
                <div class="mode-option" id="modeOpt2" onclick="selectMode('jira')">
                    <input type="radio" name="runMode" id="modeJira" value="jira">
                    <div>
                        <div class="mode-title">🚀 Jira 실제 티켓 자동 생성</div>
                        <div class="mode-desc">https://jira.secext.samsung.net 에 실제 티켓을 생성하고 링크를 반환합니다.</div>
                    </div>
                </div>
            </div>

            <button id="btnRun" class="btn btn-run" onclick="submitTicket()">
                <span>⚡</span> <span id="btnRunText">엑셀 가상 티켓 생성 및 다운로드</span>
            </button>

            <div id="resultBox" class="result-box"></div>
        </div>
        
        <!-- Local IP sharing footer -->
        <div style="text-align: center; font-size: 12px; color: var(--text-muted); margin-top: 10px;">
            📡 다른 팀원 접속 주소: <strong>http://{{ local_ip }}:5000</strong> (같은 사내 네트워크)
        </div>
    </div>

    <!-- Modal for Settings -->
    <div id="configModal" class="modal-overlay" onclick="closeConfigModal(event)">
        <div class="modal" onclick="event.stopPropagation()">
            <div class="modal-title">👤 사용자 계정 및 토큰 설정</div>
            <div class="form-group">
                <label class="form-label">테스터 영문 이름 (Tester Name)</label>
                <input type="text" id="cfgTesterName" class="form-input" value="{{ config.tester_name }}">
            </div>
            <div class="form-group">
                <label class="form-label">Jira Personal Access Token (PAT)</label>
                <input type="password" id="cfgPatToken" class="form-input" value="{{ config.pat_token }}">
                <div style="font-size: 11px; color: var(--text-muted); margin-top: 4px;">본인 지라 프로필의 Personal Access Tokens에서 발급받은 키</div>
            </div>
            <div style="display: flex; justify-content: flex-end; gap: 8px; margin-top: 20px;">
                <button class="btn btn-secondary" onclick="closeConfigModal()">취소</button>
                <button class="btn btn-primary" onclick="saveUserSettings()">저장</button>
            </div>
        </div>
    </div>

    <script>
        const uploadedImages = { 1: null, 2: null };

        function updateDueDate() {
            const sev = document.getElementById('severitySelect').value;
            fetch(`/api/calc_due?severity=${sev}`)
                .then(r => r.json())
                .then(d => { document.getElementById('dueDate').value = d.due_date; });
        }
        updateDueDate();

        function autoDetectCountry() {
            const url = document.getElementById('targetUrl').value.trim();
            if (!url) return;
            fetch(`/api/extract_country?url=${encodeURIComponent(url)}`)
                .then(r => r.json())
                .then(d => { 
                    document.getElementById('siteCode').value = d.country || ''; 
                    if (d.assignee_display) {
                        document.getElementById('assigneeField').value = d.assignee_display;
                    }
                });
        }

        function fetchSourceInfo() {
            const key = document.getElementById('sourceKey').value.trim();
            if (!key) return;
            const prevBox = document.getElementById('sourcePreview');
            prevBox.style.display = 'block';
            prevBox.innerHTML = '불러오는 중...';

            fetch(`/api/source_info?key=${encodeURIComponent(key)}`)
                .then(r => r.json())
                .then(d => {
                    if (d.error) {
                        prevBox.innerHTML = `<span style="color:red;">❌ ${d.error}</span>`;
                        return;
                    }
                    prevBox.innerHTML = `
                        <div><span class="preview-tag">${d.key}</span> <strong>${d.summary}</strong></div>
                        <div style="margin-top: 6px; color: #4a5568;">
                            컴포넌트: <strong>${d.components ? d.components[0] : 'CTA'}</strong> | 
                            우선순위: <strong>${d.priority}</strong> | 
                            페이지타입: <strong>${d.page_type}</strong>
                        </div>
                    `;
                    document.getElementById('severitySelect').value = d.priority || 'Medium';
                    updateDueDate();
                });
        }

        function triggerFileInput(idx) {
            document.getElementById(`fileInput${idx}`).click();
        }

        function handleFileSelect(event, idx) {
            const file = event.target.files[0];
            if (file) setFileToDropzone(file, idx);
        }

        function handlePaste(event, idx) {
            event.stopPropagation();
            const items = (event.clipboardData || event.originalEvent.clipboardData).items;
            for (let item of items) {
                if (item.type.indexOf('image') !== -1) {
                    const blob = item.getAsFile();
                    setFileToDropzone(blob, idx);
                    break;
                }
            }
        }

        function setFileToDropzone(file, idx) {
            const reader = new FileReader();
            reader.onload = function(e) {
                uploadedImages[idx] = { name: file.name || `capture_${idx}.png`, dataUrl: e.target.result };
                document.getElementById(`dzPrompt${idx}`).style.display = 'none';
                const img = document.getElementById(`imgPreview${idx}`);
                img.src = e.target.result;
                img.style.display = 'block';
                document.getElementById(`rmBtn${idx}`).style.display = 'block';
            };
            reader.readAsDataURL(file);
        }

        function removeImage(event, idx) {
            event.stopPropagation();
            uploadedImages[idx] = null;
            document.getElementById(`dzPrompt${idx}`).style.display = 'block';
            document.getElementById(`imgPreview${idx}`).style.display = 'none';
            document.getElementById(`rmBtn${idx}`).style.display = 'none';
            document.getElementById(`fileInput${idx}`).value = '';
        }

        function selectMode(mode) {
            document.getElementById('modeOpt1').classList.toggle('active', mode === 'excel');
            document.getElementById('modeOpt2').classList.toggle('active', mode === 'jira');
            document.getElementById('modeExcel').checked = (mode === 'excel');
            document.getElementById('modeJira').checked = (mode === 'jira');
            document.getElementById('btnRunText').innerText = (mode === 'excel') 
                ? '엑셀 가상 티켓 생성 및 다운로드' 
                : 'Jira 실제 티켓 생성하기';
        }

        function openConfigModal() { document.getElementById('configModal').style.display = 'flex'; }
        function closeConfigModal() { document.getElementById('configModal').style.display = 'none'; }
        function saveUserSettings() {
            const name = document.getElementById('cfgTesterName').value.trim();
            const pat = document.getElementById('cfgPatToken').value.trim();
            fetch('/api/save_config', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ tester_name: name, pat_token: pat })
            }).then(r => r.json()).then(d => {
                document.getElementById('currentTesterName').innerText = name;
                closeConfigModal();
                alert('사용자 설정이 저장되었습니다!');
            });
        }

        let autoWatchTimer = null;
        let lastSyncSignature = '';

        function openAlcaptureFolder() {
            fetch('/api/alcapture/open_folder', { method: 'POST' })
                .then(r => r.json())
                .then(d => {
                    const st = document.getElementById('alcaptureStatus');
                    if (st) st.innerHTML = `📂 <strong>알캡처 폴더를 열었습니다:</strong> <span style="font-family: monospace;">${d.folder}</span>`;
                });
        }

        function loadRecentCaptures(isManual = false) {
            fetch('/api/alcapture/recent')
                .then(r => r.json())
                .then(d => {
                    if (d.success && d.captures && d.captures.length > 0) {
                        const sig = d.captures.map(c => c.filename + '@' + c.mtime).join('||');
                        if (sig === lastSyncSignature && !isManual) {
                            return; // Already synced
                        }
                        lastSyncSignature = sig;

                        d.captures.forEach(c => {
                            const idx = c.slot;
                            if (idx === 1 || idx === 2) {
                                const imgSrc = c.image_url || c.data_url;
                                uploadedImages[idx] = { name: c.filename, path: c.path, url: imgSrc, dataUrl: c.data_url };
                                document.getElementById(`dzPrompt${idx}`).style.display = 'none';
                                const img = document.getElementById(`imgPreview${idx}`);
                                img.src = imgSrc;
                                img.style.display = 'block';
                                document.getElementById(`rmBtn${idx}`).style.display = 'block';
                            }
                        });

                        const st = document.getElementById('alcaptureStatus');
                        if (st) {
                            const latestTime = d.captures[d.captures.length - 1].time_str.split(' ')[1];
                            st.innerHTML = `✨ <strong>알캡처 사진 ${d.captures.length}장 자동 감지 완료!</strong> (${latestTime}) [1번째: 위치 / 2번째: 랜딩]`;
                            st.parentElement.style.background = '#e6fffa';
                            st.parentElement.style.borderColor = '#b2f5ea';
                        }
                    } else if (isManual) {
                        alert('알캡처 저장 폴더에 새 이미지가 없습니다.\n\n알캡처로 화면을 캡처하여 저장해 두시거나, [📂 알캡처 저장 폴더 열기]를 눌러 이미지를 넣어주세요.');
                    }
                })
                .catch(err => {
                    if (isManual) alert('알캡처 폴더 조회 실패: ' + err);
                });
        }

        function toggleAutoWatch(enable) {
            if (enable) {
                loadRecentCaptures();
                if (!autoWatchTimer) {
                    autoWatchTimer = setInterval(loadRecentCaptures, 3000);
                }
            } else {
                if (autoWatchTimer) {
                    clearInterval(autoWatchTimer);
                    autoWatchTimer = null;
                }
                const st = document.getElementById('alcaptureStatus');
                if (st) st.innerText = '📁 실시간 자동 감지가 일시정지 되었습니다.';
            }
        }

        // Auto-start watcher when page loads
        setTimeout(() => { toggleAutoWatch(true); }, 500);

        let progressInterval = null;

        function submitTicket() {
            const sourceKey = document.getElementById('sourceKey').value.trim();
            const targetUrl = document.getElementById('targetUrl').value.trim();
            const mode = document.querySelector('input[name="runMode"]:checked').value;
            const severity = document.getElementById('severitySelect').value;

            if (!sourceKey) { alert('원본 티켓 번호를 입력해주세요.'); return; }
            if (!targetUrl) { alert('검증 대상 URL을 입력해주세요.'); return; }

            // 1. Immediately pause auto-watcher so background polling never collides with execution
            if (autoWatchTimer) {
                clearInterval(autoWatchTimer);
                autoWatchTimer = null;
            }

            const btn = document.getElementById('btnRun');
            const resultBox = document.getElementById('resultBox');
            btn.disabled = true;
            btn.innerText = '⚡ 티켓 생성 진행 중...';
            
            resultBox.style.display = 'block';
            resultBox.className = 'result-box';
            resultBox.style.background = '#edf2f7';
            resultBox.style.borderColor = '#cbd5e0';
            resultBox.style.color = '#2d3748';

            // Show real-time progress steps so user knows it is executing smoothly
            const progressSteps = (mode === 'excel') ? [
                '⏳ [1/3] 원본 티켓 정보 조회 및 국가/담당자 매칭 중...',
                '⏳ [2/3] 캡처 이미지 확인 및 엑셀 셀 썸네일 배치 중...',
                '⏳ [3/3] 엑셀 시뮬레이션 문서 생성 및 파일 열기 중...'
            ] : [
                '⏳ [1/4] 원본 티켓 기반 신규 클론 생성 중...',
                '⏳ [2/4] 원본 연결 링크(clones) 자동 제거 중...',
                '⏳ [3/4] 이슈 캡처 스크린샷 Jira 서버 업로드 중...',
                '⏳ [4/4] 사이트, 담당자, 마감일, 본문 필드 업데이트 중...'
            ];

            let stepIdx = 0;
            resultBox.innerHTML = `<strong>${progressSteps[0]}</strong><div style="font-size:12px; color:#718096; margin-top:4px;">작업이 진행 중입니다. 잠시만 기다려주세요...</div>`;

            if (progressInterval) clearInterval(progressInterval);
            progressInterval = setInterval(() => {
                stepIdx++;
                if (stepIdx < progressSteps.length) {
                    resultBox.innerHTML = `<strong>${progressSteps[stepIdx]}</strong><div style="font-size:12px; color:#718096; margin-top:4px;">작업이 순조롭게 진행되고 있습니다...</div>`;
                }
            }, mode === 'excel' ? 800 : 4000);

            // 2. Only send base64 if there is NO local file path (clipboard paste only)
            const img1 = uploadedImages[1];
            const img2 = uploadedImages[2];
            const imagePaths = [img1?.path, img2?.path].filter(Boolean);
            const imagesB64 = [];
            if (!img1?.path && img1?.dataUrl && img1.dataUrl.startsWith('data:')) imagesB64.push(img1.dataUrl);
            if (!img2?.path && img2?.dataUrl && img2.dataUrl.startsWith('data:')) imagesB64.push(img2.dataUrl);

            const payload = {
                source_key: sourceKey,
                target_url: targetUrl,
                mode: mode,
                severity: severity,
                images: imagesB64,
                image_paths: imagePaths,
                open_after: true
            };

            fetch('/api/execute', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            })
            .then(r => {
                if (!r.ok) {
                    return r.json().then(errData => { throw new Error(errData.error || `HTTP ${r.status}`); });
                }
                return r.json();
            })
            .then(d => {
                clearInterval(progressInterval);
                btn.disabled = false;
                selectMode(mode);
                resultBox.style.display = 'block';

                if (d.success) {
                    resultBox.className = 'result-box success';
                    resultBox.style.background = '#f0fff4';
                    resultBox.style.borderColor = '#9ae6b4';
                    resultBox.style.color = '#22543d';
                    if (mode === 'excel') {
                        resultBox.innerHTML = `
                            <strong>✅ 엑셀 가상 시뮬레이션 티켓 생성 완료!</strong><br>
                            💻 <strong>엑셀 프로그램이 PC 화면에 즉시 열렸습니다!</strong><br>
                            📝 제목: ${d.summary}<br>
                            🌐 사이트: <strong>${d.site_code}</strong> | 👤 자동 매칭 담당자: <strong>${d.assignee || '미지정'}</strong><br>
                            📅 마감일: ${d.due_date} | 🧑‍💻 테스터: ${d.tester_name}<br>
                            <div style="margin-top: 10px;">
                                <a href="${d.download_url}" class="btn btn-primary" download style="text-decoration:none;">📥 생성된 엑셀 파일 다시 다운로드</a>
                            </div>
                        `;
                    } else {
                        resultBox.innerHTML = `
                            <strong>🎉 Jira 실제 티켓 생성 완료!</strong><br>
                            🎫 티켓 번호: <strong>${d.new_key}</strong><br>
                            📝 제목: ${d.summary}<br>
                            🌐 사이트: <strong>${d.site_code}</strong> | 👤 자동 매칭 담당자: <strong>${d.assignee || '미지정'}</strong><br>
                            📅 마감일: ${d.due_date} | 🧑‍💻 테스터: ${d.tester_name}<br>
                            <div style="margin-top: 10px;">
                                <a href="${d.url}" target="_blank" class="btn btn-primary" style="text-decoration:none;">🔗 Jira 티켓 바로가기</a>
                            </div>
                        `;
                    }
                } else {
                    resultBox.className = 'result-box error';
                    resultBox.style.background = '#fff5f5';
                    resultBox.style.borderColor = '#feb2b2';
                    resultBox.style.color = '#742a2a';
                    resultBox.innerHTML = `❌ 오류 발생: ${d.error || '알 수 없는 오류'}`;
                }
                const isWatch = document.getElementById('autoWatchCheck')?.checked;
                if (isWatch) setTimeout(() => { toggleAutoWatch(true); }, 1500);
            })
            .catch(err => {
                clearInterval(progressInterval);
                btn.disabled = false;
                selectMode(mode);
                resultBox.style.display = 'block';
                resultBox.className = 'result-box error';
                resultBox.style.background = '#fff5f5';
                resultBox.style.borderColor = '#feb2b2';
                resultBox.style.color = '#742a2a';
                resultBox.innerText = `통신 또는 처리 오류: ${err.message || err}`;
                const isWatch = document.getElementById('autoWatchCheck')?.checked;
                if (isWatch) setTimeout(() => { toggleAutoWatch(true); }, 1500);
            });
        }
    </script>
</body>
</html>
"""


def get_local_ip() -> str:
    """Detect office local LAN IP for sharing with team members."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


@app.route("/")
def index():
    cfg = load_config()
    return render_template_string(HTML_TEMPLATE, config=cfg, local_ip=get_local_ip())


@app.route("/api/extract_country")
def api_extract_country():
    url = request.args.get("url", "")
    country = extract_country_from_url(url)
    cfg = load_config()
    from assignee_resolver import resolve_assignee
    resolved = resolve_assignee(country, "PD", reporter_name=cfg.get("tester_name"))
    return jsonify({
        "country": country,
        "assignee_display": resolved.display,
        "assignee_name": resolved.name,
        "assignee_email": resolved.email,
        "assignee_rule": resolved.matched_rule,
        "is_reporter_fallback": resolved.is_reporter_fallback,
    })


@app.route("/api/calc_due")
def api_calc_due():
    sev = request.args.get("severity", "Medium")
    due = calculate_working_due_date(sev)
    return jsonify({"due_date": due})


@app.route("/api/source_info")
def api_source_info():
    key = request.args.get("key", "").strip()
    if not key:
        return jsonify({"error": "티켓 번호가 없습니다."}), 400
    cfg = load_config()
    cloner = SamsungJiraCloner(pat_token=cfg["pat_token"])
    try:
        info = cloner.get_issue_xml_info(key)
        return jsonify(info)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/save_config", methods=["POST"])
def api_save_config():
    data = request.json or {}
    name = data.get("tester_name", "")
    pat = data.get("pat_token", "")
    cfg = save_config(name, pat)
    return jsonify({"success": True, "config": cfg})


@app.route("/api/download/<filename>")
def api_download(filename):
    safe_path = os.path.abspath(os.path.join("reports", os.path.basename(filename)))
    if os.path.exists(safe_path):
        return send_file(safe_path, as_attachment=True)
    return "파일을 찾을 수 없습니다.", 404


@app.route("/api/alcapture/image/<filename>")
def api_alcapture_image(filename):
    import capture_watcher
    folder = capture_watcher.get_inbox_folder_path()
    safe_path = os.path.abspath(os.path.join(folder, os.path.basename(filename)))
    if not os.path.exists(safe_path):
        safe_path = os.path.abspath(os.path.join("captures", os.path.basename(filename)))
    if os.path.exists(safe_path):
        return send_file(safe_path)
    return "파일을 찾을 수 없습니다.", 404


@app.route("/api/alcapture/recent")
def api_alcapture_recent():
    import capture_watcher
    captures = capture_watcher.get_latest_captures(limit=2, max_age_hours=24, include_base64=False)
    return jsonify({
        "success": True,
        "folder": capture_watcher.get_inbox_folder_path(),
        "captures": captures,
    })


@app.route("/api/alcapture/open_folder", methods=["GET", "POST"])
def api_alcapture_open_folder():
    import capture_watcher
    ok = capture_watcher.open_inbox_folder()
    return jsonify({"success": ok, "folder": capture_watcher.get_inbox_folder_path()})


@app.route("/api/execute", methods=["POST"])
def api_execute():
    try:
        data = request.json or {}
        source_key = data.get("source_key", "").strip()
        target_url = data.get("target_url", "").strip()
        mode = data.get("mode", "excel")
        severity = data.get("severity", "Medium")
        images_b64 = data.get("images", [])
        image_paths = data.get("image_paths", [])
        open_after = data.get("open_after", True)

        if not source_key or not target_url:
            return jsonify({"success": False, "error": "필수 파라미터가 누락되었습니다."}), 400

        print("\n" + "=" * 75)
        print(f" 🚀 [티켓 생성 작업 시작] 작업 모드: {mode.upper()}")
        print(f"   - 원본 티켓 : {source_key}")
        print(f"   - 대상 URL  : {target_url}")
        print(f"   - 심각도    : {severity}")
        print("=" * 75)

        cfg = load_config()
        cloner = SamsungJiraCloner(pat_token=cfg["pat_token"])
        cloner._cached_tester_name = cfg["tester_name"]

        saved_img_paths = []
        # 1. Use direct local file paths from ALCapture inbox if provided
        for p in image_paths:
            if p and os.path.exists(p) and os.path.isfile(p):
                saved_img_paths.append(os.path.abspath(p))

        # 2. Decode base64 images if pasted from clipboard directly (no local file)
        if not saved_img_paths and images_b64:
            os.makedirs("captures", exist_ok=True)
            for idx, b64_str in enumerate(images_b64, 1):
                if not b64_str:
                    continue
                try:
                    m = re.match(r"^data:image/(\w+);base64,(.+)$", b64_str)
                    if m:
                        ext = m.group(1).replace("jpeg", "jpg")
                        raw = base64.b64decode(m.group(2))
                        fname = f"web_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{idx}.{ext}"
                        fpath = os.path.abspath(os.path.join("captures", fname))
                        with open(fpath, "wb") as f:
                            f.write(raw)
                        saved_img_paths.append(fpath)
                except Exception:
                    pass

        resolved_site = extract_country_from_url(target_url)

        if mode == "excel":
            src_info = cloner.get_issue_xml_info(source_key)
            src_comps = src_info.get("components") or []
            resolved_comp = src_comps[0] if src_comps else "CTA landing"
            due_date = calculate_working_due_date(severity)
            region_name, local_name = cloner._lookup_region_local_for_site(resolved_site)
            final_summary = f"[{resolved_site}][{src_info.get('page_type', 'PD')}] {src_info.get('clean_summary', '')}"
            steps = cloner.normalize_inherited_steps(src_info.get("steps", []), target_url, resolved_comp)

            from assignee_resolver import resolve_assignee
            resolved_assignee = resolve_assignee(
                site_code=resolved_site,
                page_type=src_info.get("page_type", "PD"),
                reporter_name=cfg["tester_name"],
            )

            sim_data = {
                "source_key": src_info["key"],
                "summary": final_summary,
                "site_code": resolved_site,
                "region": region_name,
                "local": local_name,
                "assignee": resolved_assignee.display,
                "assignee_rule": resolved_assignee.matched_rule,
                "component": resolved_comp,
                "severity": severity,
                "due_date": due_date,
                "tester_name": cfg["tester_name"],
                "target_url": target_url,
                "steps": steps,
                "expected_result": src_info.get("expected_result", "Should work properly."),
                "actual_result": src_info.get("actual_result", final_summary),
                "screenshot_paths": saved_img_paths,
                "test_env": src_info.get("test_env", "All Device (Browser)"),
            }
            excel_file = export_cloned_ticket_to_excel(sim_data, open_after=open_after)
            filename = os.path.basename(excel_file)

            print("=" * 75)
            print(" ✅ [완료] 엑셀 시뮬레이션 문서 생성 완료!")
            print(f"   - 📁 파일 경로: {excel_file}")
            print(f"   - 👤 자동 매칭 담당자: {resolved_assignee.display} ({resolved_assignee.matched_rule})")
            print("   - 💻 엑셀 프로그램이 PC 화면에 즉시 열렸습니다.")
            print("=" * 75 + "\n")

            return jsonify({
                "success": True,
                "mode": "excel",
                "summary": final_summary,
                "site_code": resolved_site,
                "assignee": resolved_assignee.display,
                "due_date": due_date,
                "tester_name": cfg["tester_name"],
                "download_url": f"/api/download/{filename}",
            })
        else:
            # Live Jira Creation
            res = cloner.create_cloned_ticket(
                source_ticket_key=source_key,
                target_url=target_url,
                severity=severity,
                screenshot_paths=saved_img_paths,
            )
            print("=" * 75)
            print(f" 🎉 [완료] Jira 실제 티켓 생성 성공! -> {res['new_key']}")
            print(f"   - 🔗 바로가기: {res['url']}")
            print("=" * 75 + "\n")

            return jsonify({
                "success": True,
                "mode": "jira",
                "new_key": res["new_key"],
                "url": res["url"],
                "summary": res["summary"],
                "site_code": res["site_code"],
                "assignee": f"{res.get('assignee')} ({res.get('assignee_name')})",
                "due_date": res["due_date"],
                "tester_name": res["tester_name"],
            })
    except Exception as e:
        print(f"\n❌ [오류 발생]: {e}\n")
        return jsonify({"success": False, "error": str(e)}), 500


def open_browser_delayed(url: str):
    time.sleep(1.2)
    webbrowser.open(url)


def run_web(host: str = "0.0.0.0", port: int = 5000, auto_open: bool = True):
    local_ip = get_local_ip()
    local_url = f"http://localhost:{port}"
    network_url = f"http://{local_ip}:{port}"
    print("=" * 80)
    print(" 🚀 Samsung Dotcom QA Ticket Assistant (Web Server)")
    print("=" * 80)
    print(f" 💻 내 PC 브라우저 주소 : {local_url}")
    print(f" 📡 다른 팀원 공유 주소 : {network_url} (같은 사내망 접속)")
    print("=" * 80)
    print("  -> 브라우저 창이 열립니다. 종료하려면 Ctrl+C 를 누르세요.\n")

    if auto_open:
        threading.Thread(target=open_browser_delayed, args=(local_url,), daemon=True).start()

    app.run(host=host, port=port, debug=False)


if __name__ == "__main__":
    run_web()
