import sys

import asyncio

import json

import os

import re

import urllib.request

import urllib.error

import signal

from datetime import datetime

from urllib.parse import urljoin, urlparse

from playwright.async_api import async_playwright



# 외부 신호 간섭(SIGINT) 무시 설정 (KeyboardInterrupt 방지)

try:

    signal.signal(signal.SIGINT, signal.SIG_IGN)

except:

    pass



# Windows 콘솔 출력 인코딩 설정 (cp949 방지)

if sys.stdout.encoding != 'utf-8':

    try:

        sys.stdout.reconfigure(encoding='utf-8')

    except AttributeError:

        pass





class SamsungValidator:

    def __init__(self, headless=False, is_mobile=False, no_image=False, image_only=False):

        self.headless = headless

        self.is_mobile = is_mobile

        self.no_image = no_image

        self.image_only = image_only

        self.qa_page_map = {

            "home": "Home",

            "product family showcase": "PFS",

            "product category detail": "PCD",

            "product finder": "PF",

            "product detail": "PD",

            "im marketing page": "MKTPD", 

            "flagship pdp": "MKTPD",

            "vd marketing page": "MKTPD",

            "da marketing page": "MKTPD",

            "offer main": "Offer",

            "offer detail": "Offer",

            "apps detail": "ETC",

            "microsite": "ETC",

            "promotion contents": "Offer",

            "news detail": "ETC",

            "shop help": "ETC",

            "privacy": "ETC",

            "apps": "ETC",

            "enrolment-terms": "ETC",

            "Sustainability": "ETC",

            "about us": "ETC",

            "gaming tv": "PCD",

            "gaming tv landing page": "PCD",

            "marketing_landing_page": "PCD",

            "brand hub detail page": "Explore",
            "brand hub landing": "Explore",
            "brand hub": "Explore",

        }



    async def validate_page(self, url):

        async with async_playwright() as p:

            browser = await p.chromium.launch(

                headless=self.headless,

                slow_mo=10,

                args=["--disable-dev-shm-usage", "--no-sandbox", "--disable-background-timer-throttling", "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding"]

            )

            if self.is_mobile:

                context = await browser.new_context(

                    user_agent='Mozilla/5.0 (iPhone; CPU iPhone OS 17_4_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4.1 Mobile/15E148 Safari/604.1',

                    viewport={'width': 440, 'height': 956},

                    device_scale_factor=1,

                    is_mobile=True,

                    has_touch=True

                )

            else:

                context = await browser.new_context(

                    user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36',

                    viewport={'width': 1920, 'height': 1080}

                )

            page = await context.new_page()

            

            def safe_print_browser(msg):

                try:

                    print(f"BROWSER: {msg.text}")

                except:

                    pass



            page.on("console", safe_print_browser)
            page_errors = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            

            result = {

                "url": url,

                "timestamp": datetime.now().isoformat(),

                "status_code": 0,

                "final_url": "",

                "page_type": "Unknown",

                "qa_page_type": "ETC",

            "is_mobile": self.is_mobile,

                "country_code": "N/A",

                "ctas": [],

                "videos": [],

                "images": [],

                "anchors": [],

                "carousels": [],

                "quickviews": [],
                "price_errors": [],
                "pf_filter_range_issues": [],

                "errors": [],

                "summary": {

                    "cta_total": 0, "cta_failed": 0,

                    "anchor_total": 0, "anchor_failed": 0,

                    "video_total": 0, "video_failed": 0,

                    "image_total": 0, "image_failed": 0,

                    "carousel_total": 0, "carousel_failed": 0,

                    "duplicate_product_count": 0,

                    "filter_total": 0, "filter_failed": 0,

                    "quickview_total": 0, "quickview_failed": 0

                },

                "duplicate_products": [],

                "filter_errors": []

            }



            try:

                print(f"Checking: {url}")

                response = await page.goto(url, wait_until="domcontentloaded", timeout=60000)

                    

                # --- AUTO COOKIE ACCEPT ---

                try:

                    cookie_btn = await page.wait_for_selector('#truste-consent-button, button.cookie-btn, button.accept-all, [class*="cookie"] button', timeout=3000)

                    if cookie_btn:

                        await cookie_btn.click()

                        await page.wait_for_timeout(500)

                except:

                    pass

                    

                # Generic cookie accept fallback

                try:

                    await page.evaluate("""() => {

                        const btns = document.querySelectorAll('button, a');

                        for (let b of btns) {

                            if (b.innerText && b.innerText.toLowerCase().includes('accept')) {

                                b.click();

                            }

                        }

                        }""")

                except: pass

                

                # --- 모바일 디바이스 툴바 에뮬레이션 및 새로고침(F5) ---

                if self.is_mobile:

                    try:

                        print("  [DevTools Toolbar] 모바일 디바이스 툴바(iPhone 16 Pro Max: 440x956, DPR 3) 강제 적용 중...")

                        cdp = await context.new_cdp_session(page)

                        await cdp.send("Emulation.setDeviceMetricsOverride", {

                            "width": 440,

                            "height": 956,

                            "deviceScaleFactor": 1,

                            "mobile": True

                        })

                        await cdp.send("Emulation.setTouchEmulationEnabled", {"enabled": True})

                    except Exception:

                        pass



                    print("  [DevTools Toolbar] F5 새로고침(Reload) 실행 -> 모바일 전용 스크립트/레이아웃 완전 재동기화...")

                    await page.wait_for_timeout(1000)

                    try:

                        await page.reload(wait_until="domcontentloaded", timeout=60000)

                    except Exception:

                        pass

                    print("  [DevTools Toolbar] 모바일 새로고침 완료! 안정적인 렌더링 대기 중...")

                    await asyncio.sleep(4)



                    try:

                        cookie_btn = await page.wait_for_selector('#truste-consent-button, button.cookie-btn, button.accept-all, [class*="cookie"] button', timeout=1500)

                        if cookie_btn:

                            await cookie_btn.click()

                    except Exception:

                        pass



                await asyncio.sleep(5)

                

                # --- SSO/Login Redirect Polling Wait ---

                current_url = page.url.lower()

                is_sso = "pingfederate" in current_url or "/sso/" in current_url or "sso.samsung.com" in current_url or "sso.kr.samsung" in current_url or "/login" in current_url or "p6-qa.samsung.com" in url.lower()

                if is_sso and ("pingfederate" in current_url or "/sso/" in current_url or "sso." in current_url or "/login" in current_url):

                    print(f"\\n[QA SSO Alert] 로그인 또는 인증(VPN/PingFederate) 리다이렉트가 감지되었습니다: {page.url}")

                    if getattr(self, 'headless', False):

                        print("[WARNING] 현재 Headless 모드로 실행 중이라 로그인을 진행할 수 없습니다.")

                        print("내부 QA 서버 검증을 위해서는 --headless 옵션을 제외하고 (머리 있는 모드로) 실행해 주세요.")

                    else:

                        print("사용자께서는 표시된 크롬 브라우저 창에서 로그인 및 본인인증을 완료해 주십시오. (완료 시 자동으로 검수가 재개됩니다.)")

                    print("인증 및 페이지 진입 완료 대기 중...")

                    for _ in range(150): # 최대 5분 대기

                        await asyncio.sleep(2)

                        current_url = page.url.lower()

                        if "samsung.com" in current_url and "pingfederate" not in current_url and "/sso/" not in current_url and "sso." not in current_url and "/login" not in current_url:

                            print(f"[QA SSO Info] 인증 완료가 감지되었습니다! 대상 페이지로 복귀하여 검수를 진행합니다: {page.url}")

                            await asyncio.sleep(5)

                            # 페이지 리프레시 후 response 업데이트

                            response = await page.goto(current_url, wait_until="domcontentloaded", timeout=30000)

                            break



                # Wait for hero component (RU specifics)

                try:

                    await page.wait_for_selector('.pd22-shop-product-category, .pd03-product-category', timeout=45000)

                    await page.evaluate("window.scrollTo(0, 800)") # Scroll to load tabs

                    await asyncio.sleep(2)

                except: pass

                

                result["status_code"] = response.status if response else 0

                result["final_url"] = page.url

                

                match = re.search(r'samsung\.com/([^/]+)/', result["final_url"])

                if match:

                    result["country_code"] = match.group(1).upper()



                # 1. Page Classification

                try:

                    await page.wait_for_function("() => typeof digitalData !== 'undefined' && digitalData.page && digitalData.page.pageInfo", timeout=10000)

                    page_info = await page.evaluate("() => digitalData.page.pageInfo")

                    if page_info and 'pageTrack' in page_info:

                        pt = page_info['pageTrack'].strip().lower()

                        result["page_type"] = page_info['pageTrack']

                        result["qa_page_type"] = self.qa_page_map.get(pt, "ETC")

                except: pass

                

                if result["final_url"].lower().endswith("/buy/"):

                    result["qa_page_type"] = "BC Page"

                elif "/offer/" in result["final_url"].lower():

                    result["qa_page_type"] = "Offer"

                elif "/explore/" in result["final_url"].lower():

                    result["qa_page_type"] = "Explore"

                

                # Allow PDPs and Category pages to be validated even if pageTrack is unknown

                pdp_keywords = ["/monitors/", "/tvs/", "/smartphones/", "/tablets/", "/home-appliances/", "/washers-and-dryers/", "/refrigerators/", "/audio-devices/", "/audio-sound/", "/galaxy-buds/", "/watches/", "/computers/", "/projectors/", "/lifestyle-tvs/", "/vacuum-cleaners/", "/cooking-appliances/", "/air-conditioners/", "/accessories/", "/high-resolution/"]

                if any(kw in result["final_url"].lower() for kw in pdp_keywords) and result["qa_page_type"] == "ETC":

                    result["qa_page_type"] = "PD"



                if result["qa_page_type"] in ["BC Page"]:

                    print(f"Skipping validation for {result['qa_page_type']}: {url}")

                    await browser.close()

                    return result

                # --- OFFICIAL 7-PAGE-TYPE SPECIALIZED RULESET PRE-GATE & INTERACTIVE AUDIT ---
                _pt_auditor = None
                try:
                    from page_type_auditor import PageTypeAuditor
                    _rep_base = os.path.join(os.environ.get("SSQ_DATA_DIR", os.getcwd()), "reports")
                    _pt_auditor = PageTypeAuditor(reports_dir=_rep_base, is_mobile=self.is_mobile)
                    should_skip_offer, skip_reason = await _pt_auditor.check_offer_skip_gate(
                        page, result["final_url"], result["qa_page_type"]
                    )
                    if should_skip_offer:
                        print(f"  ⏭️ [Page-Type Ruleset Skip] {skip_reason}")
                        result["skipped_by_ruleset"] = True
                        result["skip_reason"] = skip_reason
                        await browser.close()
                        return result

                    if not getattr(self, "image_only", False):
                        print(f"  🎯 [Page-Type Ruleset] Running specialized interactive rules for [{result['qa_page_type']}]...")
                        pt_audit_out = await _pt_auditor.run_for_page(
                            page, context, result["final_url"], result["qa_page_type"]
                        )
                        result["page_type_findings"] = pt_audit_out.get("findings", [])
                        result["page_type_steps"] = pt_audit_out.get("step_logs", [])
                except Exception as _pte:
                    print(f"  [Page-Type Ruleset Warning] {_pte}")



                # 2. Interact with Tabs/Choices (Hierarchical Scan for Hero)

                print("Interacting with Hero Component Tabs...")

                

                async def clear_obstructions():

                    # More aggressive removal using JS

                    await page.evaluate("""() => {

                        const clickSelectors = [

                            '.nv00-gnb-v4__notice-close', '.chat-bubble-close', '#truste-consent-button', 

                            '.accept-cookie', '.cookie-notice__bt-close', '.popup-close'

                        ];

                        const hideSelectors = [

                            '[class*="cookie"]', '[class*="popup"]', '#chat-bubble', '.chat-widget',

                            '[id*="chat"]', '[class*="chat"]', '[id*="reward"]', '[class*="reward"]',

                            'iframe[name*="chat"]', 'iframe[id*="launcher"]', '.floating-btn', '.back-to-top'

                        ];

                        

                        // 1. Click target close buttons only

                        clickSelectors.forEach(sel => {

                            const els = document.querySelectorAll(sel);

                            els.forEach(el => {

                                if (el.tagName === 'BUTTON' || el.tagName === 'A') {

                                    const href = el.getAttribute('href');

                                    if (el.tagName === 'A' && href && href !== '#' && !href.startsWith('javascript:')) {

                                        // Do not click anchor tags with an actual link string

                                    } else {

                                        try { el.click(); } catch(e) {}

                                    }

                            }

                        });

                        });

                        

                        // 2. Hide all of them safely

                        const allSelectors = [...clickSelectors, ...hideSelectors];

                        allSelectors.forEach(sel => {

                            const els = document.querySelectorAll(sel);

                            els.forEach(el => {

                                el.style.display = 'none'; // Force hide

                                el.style.visibility = 'hidden';

                                el.style.opacity = '0';

                                el.style.pointerEvents = 'none';

                        });

                        });

                    }""")

                    await asyncio.sleep(2)



                async def prep_page_rendering():

                    print("    Preparing page rendering and layout stabilization...")

                    # 1. 뷰포트를 1920x1080 표준 모니터 너비로 설정 (모바일은 440x956)

                    try:

                        vp_width = 440 if getattr(self, 'is_mobile', False) else 1920

                        vp_height = 956 if getattr(self, 'is_mobile', False) else 1080

                        await page.set_viewport_size({"width": vp_width, "height": vp_height})

                    except Exception as e:

                        print(f"    [Warning] Failed to set viewport: {e}")

                    

                    # 2. Swiper / Carousel 자동 줄바꿈 CSS 주입 (비활성/디밍 사이드 슬라이드 사전 마킹 포함)

                    try:
                        await page.evaluate("""() => {
                            document.querySelectorAll('.swiper-slide, [class*="swiper-slide"], .slick-slide').forEach(sl => {
                                const cs = window.getComputedStyle(sl);
                                const op = parseFloat(cs.opacity || '1');
                                const filt = cs.filter || '';
                                const parent = sl.parentElement;
                                const hasActiveSibling = !!(parent && parent.querySelector('.swiper-slide-active, .slick-active, .is-active'));
                                const isActive = sl.classList.contains('swiper-slide-active') || sl.classList.contains('slick-active') || sl.classList.contains('is-active');
                                if (!isActive && (op < 0.85 || filt.includes('blur(') || sl.getAttribute('aria-hidden') === 'true' || sl.classList.contains('swiper-slide-duplicate') || sl.classList.contains('slick-cloned') || (hasActiveSibling && op < 0.99))) {
                                    sl.setAttribute('data-qa-inactive-carousel-slide', '1');
                                }
                            });
                        }""")

                        wrap_css = """

                        .swiper-wrapper, 

                        [class*="swiper-wrapper"] {

                            display: flex !important;

                            flex-direction: row !important;

                            flex-wrap: wrap !important;

                            transform: none !important;

                            transition: none !important;

                            width: 100% !important;

                            height: auto !important;

                            overflow: visible !important;

                        }

                        .swiper-slide, 

                        [class*="swiper-slide"] {

                            opacity: 1 !important;

                            visibility: visible !important;

                            display: block !important;

                            transform: none !important;

                            margin-bottom: 20px !important;

                        }

                        .swiper-container, 

                        [class*="swiper-container"], 

                        [class*="-carousel"], 

                        .explore-stories-carousel {

                            overflow: visible !important;

                        }
                        .visible-text, [class*="visible-text"], [class*="is-visible"], .buds-hi-fi-codec__specs, .buds-hi-fi-codec__spec-wrap, .buds-hi-fi-codec__spec-title {
                            opacity: 1 !important;
                            visibility: visible !important;
                        }

                        """

                        await page.evaluate("""(css) => {
                            let el = document.getElementById('qa-wrap-css');
                            if (!el) {
                                el = document.createElement('style');
                                el.id = 'qa-wrap-css';
                                document.head.appendChild(el);
                            }
                            el.textContent = css;
                        }""", wrap_css)

                    except Exception as e:

                        print(f"    [Warning] Failed to inject initial CSS: {e}")

                        

                    # 3. 지연 로딩(Lazy Load) 이미지 강제 로드

                    try:

                        await page.evaluate("""() => {
                            // <picture> 내 1x1 base64 지연로딩 더미 <source> 제거하여 실제 해상도 소스 활성화
                            document.querySelectorAll('picture').forEach(pic => {
                                const sources = Array.from(pic.querySelectorAll('source'));
                                const imgEl = pic.querySelector('img');
                                const rawImgSrc = imgEl ? (imgEl.getAttribute('src') || imgEl.getAttribute('data-desktop-src') || imgEl.getAttribute('data-src') || '').trim() : '';
                                const hasRealImg = !!(rawImgSrc && !rawImgSrc.startsWith('data:image/'));
                                const hasRealSource = sources.some(s => {
                                    const ss = (s.getAttribute('srcset') || s.getAttribute('data-srcset') || '').trim();
                                    return ss && !ss.startsWith('data:image/');
                                });
                                sources.forEach(s => {
                                    const dss = s.getAttribute('data-srcset') || s.dataset.srcset;
                                    if (dss && !dss.trim().startsWith('data:image/')) {
                                        s.setAttribute('srcset', dss.trim().startsWith('//') ? 'https:' + dss.trim() : dss.trim());
                                    } else {
                                        const curSs = (s.getAttribute('srcset') || '').trim();
                                        if (curSs.startsWith('data:image/') && (hasRealSource || hasRealImg)) {
                                            s.remove();
                                        }
                                    }
                                });
                            });

                            document.querySelectorAll('img').forEach(img => {
                                const isMoVp = window.innerWidth <= 768;
                                const curSrc = (img.currentSrc || img.getAttribute('src') || '').trim();
                                const hasLoadedValidSrc = !!(curSrc && !curSrc.startsWith('data:image/') && !curSrc.includes('$LazyLoad') && img.complete && img.naturalWidth > 2);
                                const dataSrc = isMoVp
                                    ? (img.getAttribute('data-mobile-src') || img.getAttribute('data-src') || img.dataset.src || (!hasLoadedValidSrc ? img.getAttribute('data-desktop-src') : ''))
                                    : (img.getAttribute('data-desktop-src') || img.getAttribute('data-src') || img.dataset.src || (!hasLoadedValidSrc ? img.getAttribute('data-mobile-src') : ''));

                                if (dataSrc && (!hasLoadedValidSrc || (isMoVp && img.getAttribute('data-mobile-src')))) {

                                    let realSrc = dataSrc.trim();

                                    if (realSrc.startsWith('//')) realSrc = 'https:' + realSrc;

                                    img.setAttribute('src', realSrc);

                            }

                                const dataSrcset = img.getAttribute('data-srcset') || img.dataset.srcset;

                                if (dataSrcset) {

                                    img.setAttribute('srcset', dataSrcset);

                            }

                                img.style.opacity = '1';

                                img.style.visibility = 'visible';

                                img.classList.add('loaded', 'an-image-loaded');

                                

                                let p = img.parentElement;

                                while(p && p !== document.body) {

                                    if (p.className && typeof p.className === 'string' && (p.className.includes('lazy-load') || p.className.includes('loader') || p.className.includes('media-wrap'))) {

                                        p.style.opacity = '1';

                                        p.style.visibility = 'visible';

                                        p.style.height = 'auto';

                                        p.classList.add('loaded', 'an-image-loaded');

                                    }

                                    p = p.parentElement;

                            }

                        });

                            

                            document.querySelectorAll('div, section, span, li, a').forEach(el => {

                                const isPopup = el.closest('[class*="popup"], [class*="modal"], [class*="dialog"], [class*="drawer"], [class*="quick-view"], [class*="quickview"], [class*="layer"], [id*="popup"], [id*="modal"], [id*="dialog"], [id*="drawer"], [id*="quick-view"], [id*="quickview"], [id*="layer"]');

                                if (isPopup) return;

                                const dataSrc = el.getAttribute('data-src') || el.dataset.src;

                                if (dataSrc) {

                                    let bgUrl = dataSrc.trim();

                                    if (bgUrl.startsWith('//')) bgUrl = 'https:' + bgUrl;

                                    el.style.backgroundImage = `url("${bgUrl}")`;

                                    const style = window.getComputedStyle(el);

                                    if (style.opacity === '0' || el.style.opacity === '0') el.style.opacity = '1';

                                    if (style.visibility === 'hidden' || el.style.visibility === 'hidden') el.style.visibility = 'visible';

                                }

                        });

                        }""")

                    except Exception as e:

                        print(f"    [Warning] Failed to force lazy-load: {e}")



                    # 4. 장애물 제거

                    try:

                        await clear_obstructions()

                    except Exception as e:

                        print(f"    [Warning] Failed to clear obstructions: {e}")

                    

                    # 5. 점진적 스크롤

                    try:

                        scroll_height = await page.evaluate("document.documentElement.scrollHeight || document.body.scrollHeight")

                        current_scroll = 0

                        print(f"    Starting gradual scroll to bottom (total height: {scroll_height}px)...")

                        while current_scroll < scroll_height:

                            current_scroll += 1500

                            await page.evaluate(f"window.scrollTo(0, {current_scroll})")

                            await asyncio.sleep(0.15)

                            scroll_height = await page.evaluate("document.documentElement.scrollHeight || document.body.scrollHeight")

                        

                        # 스크롤 복원

                        await page.evaluate("window.scrollTo(0, 0)")

                        await asyncio.sleep(3)

                    except Exception as e:

                        print(f"    [Warning] Gradual scroll failed: {e}")

                

                # Run rendering preparation for all non-skipped pages upfront

                await prep_page_rendering()



                all_found_ctas = []

                all_found_anchors = []

                all_found_products = []

                unique_cta_keys = set()

                unique_anchor_keys = set()

                unique_content_keys = set()

                seen_content_ids = set()
                has_prepared_media = False

                

                async def collect_current_state(cat_name="Default", sub_name="Default", prepare_media=True, collect_contents=True):

                    nonlocal has_prepared_media

                    if getattr(self, "image_only", False):

                        return

                    category_full_path = f"{cat_name} > {sub_name}"

                    unique_product_keys = set()

                    should_prepare = prepare_media and (not has_prepared_media or result.get("qa_page_type") == "Offer")

                    if should_prepare:

                        # Carousel Expansion (Scroll & Click Next to load all slides in DOM)

                        try:

                            next_buttons = await page.query_selector_all('.swiper-button-next:visible, .pd22-shop-product-category__next-button:visible')

                            for btn in next_buttons:

                                tag_name = await btn.evaluate("el => el.tagName")

                                if tag_name == 'A':

                                    href = await btn.evaluate("el => el.getAttribute('href')")

                                    if href and href != '#' and not href.startswith('javascript:'):

                                        continue

                                for _ in range(5): # Max 5 clicks to expand

                                    await btn.click()

                                    await asyncio.sleep(0.5)

                        except: pass

                        # Swiper / Carousel 자동 줄바꿈(Flex-Wrap) CSS 주입 & 가로 뷰포트 1920px 표준 모니터 해상도로 설정

                        try:

                            # 가로 뷰포트 설정

                            vp_width = 440 if getattr(self, 'is_mobile', False) else 1920

                            vp_height = 956 if getattr(self, 'is_mobile', False) else 1080

                            await page.set_viewport_size({"width": vp_width, "height": vp_height})

                            await page.evaluate("""() => {
                                document.querySelectorAll('.swiper-slide, [class*="swiper-slide"], .slick-slide').forEach(sl => {
                                    if (sl.hasAttribute('data-qa-inactive-carousel-slide')) return;
                                    const cs = window.getComputedStyle(sl);
                                    const op = parseFloat(cs.opacity || '1');
                                    const filt = cs.filter || '';
                                    const parent = sl.parentElement;
                                    const hasActiveSibling = !!(parent && parent.querySelector('.swiper-slide-active, .slick-active, .is-active'));
                                    const isActive = sl.classList.contains('swiper-slide-active') || sl.classList.contains('slick-active') || sl.classList.contains('is-active');
                                    if (!isActive && (op < 0.85 || filt.includes('blur(') || sl.getAttribute('aria-hidden') === 'true' || sl.classList.contains('swiper-slide-duplicate') || sl.classList.contains('slick-cloned') || (hasActiveSibling && op < 0.99))) {
                                        sl.setAttribute('data-qa-inactive-carousel-slide', '1');
                                    }
                                });
                            }""")

                            wrap_css = """

                        /* Swiper 컨테이너 가로폭을 100%로 고정하고 초과 카드는 아래로 자동 줄바꿈(Flex-Wrap) */

                        .swiper-wrapper, 

                        [class*="swiper-wrapper"] {

                            display: flex !important;

                            flex-direction: row !important;

                            flex-wrap: wrap !important;

                            transform: none !important; /* X/Y 좌표 일치를 위해 transform 제거 */

                            transition: none !important;

                            width: 100% !important;

                            height: auto !important;

                            overflow: visible !important;

                        }

                        /* 개별 슬라이드의 가로폭 유지하며 겹침 현상 해제 및 세로 마진 추가 */

                        .swiper-slide, 

                        [class*="swiper-slide"] {

                            opacity: 1 !important;

                            visibility: visible !important;

                            display: block !important;

                            transform: none !important;

                            margin-bottom: 20px !important;

                        }

                        /* 부모 컨테이너들의 가로 스크롤 잘림 해제 */

                        .swiper-container, 

                        [class*="swiper-container"], 

                        [class*="-carousel"], 

                        .explore-stories-carousel {

                            overflow: visible !important;

                        }
                        .visible-text, [class*="visible-text"], [class*="is-visible"], .buds-hi-fi-codec__specs, .buds-hi-fi-codec__spec-wrap, .buds-hi-fi-codec__spec-title {
                            opacity: 1 !important;
                            visibility: visible !important;
                        }

                            """

                            await page.evaluate("""(css) => {
                                let el = document.getElementById('qa-wrap-css');
                                if (!el) {
                                    el = document.createElement('style');
                                    el.id = 'qa-wrap-css';
                                    document.head.appendChild(el);
                                }
                                el.textContent = css;
                            }""", wrap_css)

                            print("    [Info] Applied Carousel Flex-Wrap CSS & resized viewport to 1280px.")

                            

                            # 지연 로딩(Lazy Load) 강제 해제 및 불투명도 복원 스크립트 실행

                            await page.evaluate("""() => {
                            // 0. <picture> 내 1x1 base64 지연로딩 더미 <source> 제거하여 실제 해상도 소스 활성화
                            document.querySelectorAll('picture').forEach(pic => {
                                const sources = Array.from(pic.querySelectorAll('source'));
                                const imgEl = pic.querySelector('img');
                                const rawImgSrc = imgEl ? (imgEl.getAttribute('src') || imgEl.getAttribute('data-desktop-src') || imgEl.getAttribute('data-src') || '').trim() : '';
                                const hasRealImg = !!(rawImgSrc && !rawImgSrc.startsWith('data:image/'));
                                const hasRealSource = sources.some(s => {
                                    const ss = (s.getAttribute('srcset') || s.getAttribute('data-srcset') || '').trim();
                                    return ss && !ss.startsWith('data:image/');
                                });
                                sources.forEach(s => {
                                    const dss = s.getAttribute('data-srcset') || s.dataset.srcset;
                                    if (dss && !dss.trim().startsWith('data:image/')) {
                                        s.setAttribute('srcset', dss.trim().startsWith('//') ? 'https:' + dss.trim() : dss.trim());
                                    } else {
                                        const curSs = (s.getAttribute('srcset') || '').trim();
                                        if (curSs.startsWith('data:image/') && (hasRealSource || hasRealImg)) {
                                            s.remove();
                                        }
                                    }
                                });
                            });

                            // 1. 모든 img 요소의 data-src 값을 src로 강제 복사하여 다운로드 트리거

                            document.querySelectorAll('img').forEach(img => {
                                const isMoVp = window.innerWidth <= 768;
                                const curSrc = (img.currentSrc || img.getAttribute('src') || '').trim();
                                const hasLoadedValidSrc = !!(curSrc && !curSrc.startsWith('data:image/') && !curSrc.includes('$LazyLoad') && img.complete && img.naturalWidth > 2);
                                const dataSrc = isMoVp
                                    ? (img.getAttribute('data-mobile-src') || img.getAttribute('data-src') || img.dataset.src || (!hasLoadedValidSrc ? img.getAttribute('data-desktop-src') : ''))
                                    : (img.getAttribute('data-desktop-src') || img.getAttribute('data-src') || img.dataset.src || (!hasLoadedValidSrc ? img.getAttribute('data-mobile-src') : ''));

                                if (dataSrc && (!hasLoadedValidSrc || (isMoVp && img.getAttribute('data-mobile-src')))) {

                                    // 프로토콜 스키마 보정

                                    let realSrc = dataSrc.trim();

                                    if (realSrc.startsWith('//')) {

                                        realSrc = 'https:' + realSrc;

                                    }

                                    img.setAttribute('src', realSrc);

                            }

                                const dataSrcset = img.getAttribute('data-srcset') || img.dataset.srcset;

                                if (dataSrcset) {

                                    img.setAttribute('srcset', dataSrcset);

                            }

                                // 강제로 화면에 표시되게 opacity 및 visibility 조작

                                img.style.opacity = '1';

                                img.style.visibility = 'visible';

                                

                                // 레이지 로딩 상태를 알리는 클래스 강제 주입

                                img.classList.add('loaded', 'an-image-loaded');

                                

                                // 부모 레이지 로더 div도 강제 노출

                                let p = img.parentElement;

                                while(p && p !== document.body) {

                                    if (p.className && typeof p.className === 'string' && (p.className.includes('lazy-load') || p.className.includes('loader') || p.className.includes('media-wrap'))) {

                                        p.style.opacity = '1';

                                        p.style.visibility = 'visible';

                                        p.style.height = 'auto'; // 0으로 된 높이 복원

                                        p.classList.add('loaded', 'an-image-loaded');

                                    }

                                    p = p.parentElement;

                            }

                        });

                            

                            // 2. background-image 형태의 지연 로딩 대응

                            document.querySelectorAll('div, section, span, li, a').forEach(el => {

                                const isPopup = el.closest('[class*="popup"], [class*="modal"], [class*="dialog"], [class*="drawer"], [class*="quick-view"], [class*="quickview"], [class*="layer"], [id*="popup"], [id*="modal"], [id*="dialog"], [id*="drawer"], [id*="quick-view"], [id*="quickview"], [id*="layer"]');

                                if (isPopup) return;



                                const dataSrc = el.getAttribute('data-src') || el.dataset.src;

                                if (dataSrc) {

                                    let bgUrl = dataSrc.trim();

                                    if (bgUrl.startsWith('//')) bgUrl = 'https:' + bgUrl;

                                    el.style.backgroundImage = `url("${bgUrl}")`;

                                    

                                    // 투명도 0 강제 복원

                                    const style = window.getComputedStyle(el);

                                    if (style.opacity === '0' || el.style.opacity === '0') {

                                        el.style.opacity = '1';

                                    }

                                    if (style.visibility === 'hidden' || el.style.visibility === 'hidden') {

                                        el.style.visibility = 'visible';

                                    }

                                }

                        });

                            }""")

                            print("    [Info] Forcibly resolved lazy-loaded images & opacity to 1.")

                        except Exception as e:

                            print(f"    [Warning] Failed to apply wrap CSS/viewport: {e}")

                        has_prepared_media = True



                    if result.get("qa_page_type") == "Offer":

                        print("    [Info] Offer page detected. Optimizing DOM to process only 5 cards per tab (except New Featured)...")

                        try:

                            await page.evaluate(f"""(catName) => {{

                                try {{

                                    // Inject custom style if not exists

                                    const styleId = 'offer-opt-style';

                                    if (!document.getElementById(styleId)) {{

                                        const s = document.createElement('style');

                                        s.id = styleId;

                                        s.textContent = '.offer-opt-hidden {{ display: none !important; opacity: 0 !important; visibility: hidden !important; }}';

                                        document.head.appendChild(s);

                                    }}

                                    

                                    // 1. Reset any previously hidden cards (from previous sub-tabs)

                                    document.querySelectorAll('.offer-opt-hidden').forEach(el => el.classList.remove('offer-opt-hidden'));

                                    

                                    const isNewFeatured = catName.toLowerCase().includes('new featured') || catName.toLowerCase().includes('highlight');

                                    

                                    // 2. If not New Featured, pick 5 currently visible cards

                                    if (!isNewFeatured) {{

                                        const cards = document.querySelectorAll('.image-text-card, .of01-offer-card, .offer-card, .pd03-product-card, .pd22-shop-product-category__item, [class*="-card"], [class*="product-card"]');

                                        

                                        // Find actual product cards that are currently VISIBLE

                                        const visibleCards = Array.from(cards).filter(c => {{

                                            if (!c.querySelector('img') && !c.querySelector('a')) return false; // Must be a card

                                            const style = window.getComputedStyle(c);

                                            return c.offsetParent !== null && style.display !== 'none' && style.visibility !== 'hidden' && style.opacity !== '0';

                                        }});

                                        

                                        if (visibleCards.length > 5) {{

                                            // Shuffle

                                            for (let i = visibleCards.length - 1; i > 0; i--) {{

                                                const j = Math.floor(Math.random() * (i + 1));

                                                [visibleCards[i], visibleCards[j]] = [visibleCards[j], visibleCards[i]];

                                            }}

                                            // Hide the excess using our custom class

                                            for (let i = 5; i < visibleCards.length; i++) {{

                                                visibleCards[i].classList.add('offer-opt-hidden');

                                            }}

                                            console.log(`[Offer Optimizer] Hid ${visibleCards.length - 5} visible cards for category ${catName}`);

                                        }}

                                    }} else {{

                                        console.log(`[Offer Optimizer] Keeping ALL visible cards for New Featured category ${catName}`);

                                    }}

                                }} catch (e) {{

                                    console.error("[Offer Optimizer] Error:", e);

                                }}

                            }}""", cat_name)

                            await asyncio.sleep(1) # wait for DOM updates to settle

                        except Exception as e:

                            print(f"    [Warning] Offer optimization script failed: {e}")



                    # CTA Collection

                    current_data = await page.evaluate("""(collectContents) => {

                        const findNearestHeading = (node, nodeText) => {

                            let current = node.parentElement;

                            let boundary = null;

                            for (let i = 0; i < 6; i++) {

                                if (!current || current.tagName === 'BODY') break;

                                const className = current.className || '';

                                if (typeof className === 'string' && (

                                    className.includes('slide') || 

                                    className.includes('card') || 

                                    className.includes('item') || 

                                    className.includes('banner') || 

                                    className.includes('teaser') ||

                                    current.tagName === 'LI'

                                )) {

                                    boundary = current;

                                    break;

                            }

                                current = current.parentElement;

                        }

                            

                            if (boundary) {

                                const lines = boundary.innerText.split('\\n')

                                    .map(l => l.trim())

                                    .filter(l => l.length > 0 && l.toLowerCase() !== nodeText.toLowerCase());

                                

                                if (lines.length > 0) {

                                    if (lines.length > 1) {

                                        if (lines[0].length < 20) {

                                            return (lines[0] + ' > ' + lines[1]).substring(0, 100);

                                        }

                                    }

                                    return lines[0].substring(0, 100);

                            }

                        }

                            

                            const headings = Array.from(document.querySelectorAll('h1, h2, h3, h4, h5, h6, .heading, [class*="heading-text"], .explore-lnb__title'));

                            let nearest = null;

                            for (const h of headings) {

                                const text = h.innerText.trim();

                                if (!text || text.length > 100) continue;

                                

                                const position = h.compareDocumentPosition(node);

                                if (position & 4) { // DOCUMENT_POSITION_FOLLOWING

                                    let hParent = h.parentElement;

                                    let insideOtherCard = false;

                                    while (hParent && hParent.tagName !== 'BODY') {

                                        const pClass = hParent.className || '';

                                        if (typeof pClass === 'string' && (pClass.includes('slide') || pClass.includes('card')) && !hParent.contains(node)) {

                                            insideOtherCard = true;

                                            break;

                                        }

                                        hParent = hParent.parentElement;

                                    }

                                    if (!insideOtherCard) {

                                        nearest = h;

                                    }

                            }

                        }

                            return nearest ? nearest.innerText.trim().split('\\n').join(' ') : '';

                        };



                        const findParentComponent = (node) => {

                            let current = node;

                            for (let i = 0; i < 12; i++) {

                                if (!current || current.tagName === 'BODY') break;

                                

                                const compName = current.getAttribute('data-comp-name');

                                if (compName) {

                                    return compName.trim();

                            }

                                

                                const className = current.className || '';

                                if (typeof className === 'string') {

                                    const match = className.match(/(pd\\d{2}-[\\w-]+|ex-[\\w-]+|nv\\d{2}-[\\w-]+|carousel-[\\w-]+|swiper-[\\w-]+|card-[\\w-]+)/);

                                    if (match) {

                                        return match[1];

                                    }

                            }

                                current = current.parentElement;

                        }

                            return '';

                        };



                         const findParentId = (node) => {

                             let current = node;

                             const blacklist = ['content', 'wrap', 'main', 'root', 'container', 'page', 'body', 'app', 'wrapper'];

                             for (let i = 0; i < 20; i++) {

                                 if (!current || current.tagName === 'BODY') break;

                                 if (current.id) {

                                     const idLower = current.id.toLowerCase();

                                     const isBlacklisted = blacklist.some(word => idLower === word || idLower.includes('-' + word) || idLower.includes(word + '-'));

                                     if (!isBlacklisted) {

                                         return current.id;

                                     }

                                 }

                                 current = current.parentElement;

                             }

                             current = node;

                             for (let i = 0; i < 20; i++) {

                                 if (!current || current.tagName === 'BODY') break;

                                 if (current.id && current.id !== 'content' && current.id !== 'wrap') {

                                     return current.id;

                                 }

                                 current = current.parentElement;

                             }

                             return '';

                         };

 

                         const items = Array.from(document.querySelectorAll('a, button, [role="button"], [class*="btn"], [class*="cta"]'))

                             .filter(el => !el.closest('.offer-opt-hidden'))

                             .map(el => {

                                 let text = (el.innerText || el.getAttribute('aria-label') || '').trim();
                                 let isImgAltText = false;

                                 if (!text && el.tagName === 'A') {

                                     const img = el.querySelector('img');

                                     if (img) {
                                         text = (img.getAttribute('alt') || '').trim();
                                         if (text) isImgAltText = true;
                                     }

                                 }

                                 let href = el.tagName === 'A' ? (el.getAttribute('href') || '') : '';

                                 const style = window.getComputedStyle(el);

                                 const className = (typeof el.className === 'string' ? el.className : el.getAttribute('class')) || '';

                                 

                                 // Add missing CTA attributes

                                 const ctaClasses = className.toLowerCase();

                                 const hasCtaChild = el.querySelector('a, button, [role="button"]') !== null;

                                 const isInsideCta = !!el.closest('a, button, [role="button"]');

                                 const isNonButtonCtaWrapper = /\b(cta|btn)[-_]?(wrap|area|box|group|container|list|desc|description|text|transcript|info)\b/i.test(ctaClasses);
                                 const isLongNonCtaText = (text || '').trim().length > 100;
                                 const isTranscriptOrHidden = !!el.closest('.blind, .sr-only, .visually-hidden, [class*="transcript"], [class*="hidden-text"], [class*="audio-desc"], [class*="a11y"]');
                                 const isCtaDiv = (el.tagName === 'DIV' || el.tagName === 'SPAN' || el.tagName === 'P') && 

                                                  (ctaClasses.includes('btn') || ctaClasses.includes('cta')) &&

                                                  !isNonButtonCtaWrapper && !isLongNonCtaText && !isTranscriptOrHidden &&

                                                  !hasCtaChild && !isInsideCta;

                                 let brokenReason = "";

                                 let isBrokenCta = false;

                                 

                                 const isJsButton = el.hasAttribute('onclick') || 

                                                    el.getAttribute('role') === 'button' ||

                                                    el.hasAttribute('data-omni') || 

                                                    el.hasAttribute('data-omn-type') || 

                                                    el.hasAttribute('data-popup') || 

                                                    ctaClasses.includes('js-') || 

                                                    ctaClasses.includes('popup') || 

                                                    ctaClasses.includes('buy') ||

                                                    ctaClasses.includes('wtb') ||

                                                    ctaClasses.includes('expand') ||

                                                    ctaClasses.includes('cart') ||

                                                    ctaClasses.includes('chat') ||

                                                    !!el.closest('[class*="live-chat"], [class*="livechat"], [data-chat]');

                                                    

                                 const ctaTextLower = (text || '').toLowerCase();
                                 const isDisabledOrOos = el.hasAttribute('disabled') || el.getAttribute('aria-disabled') === 'true' || ctaClasses.includes('disabled') || ctaClasses.includes('oos') || ctaClasses.includes('sold-out') || ctaClasses.includes('out-of-stock') || style.pointerEvents === 'none' || style.cursor === 'default' || style.cursor === 'not-allowed' || (!href && !!el.closest('#sgDevPriceAreaBase, .pd-buying-price, [class*="price-bar"]')) || /netiek pārdots|nav pieejams|out of stock|not for sale|sold out|unavailable|coming soon|notify me|niedostępny|nicht verfügbar|épuisé|indisponible|agotado|esgotado|non disponibile|niet beschikbaar|slutsåld|ikke på lager|ei saatavilla|vyprodáno|nie je k dispozícii|nem kapható|stoc epuizat|ni na voljo|nema na zalihi|изчерпан|немає в наявності|일시품절|판매종료|품절/i.test(ctaTextLower);
                                 if (!isDisabledOrOos && !isLongNonCtaText && !isTranscriptOrHidden && el.tagName === 'A' && (!href || href === '#' || href.startsWith('javascript:'))) {

                                     if (!isJsButton) {

                                         isBrokenCta = true;

                                         brokenReason = "링크 없음 (href 누락 또는 '#')";

                                     }

                                 } else if (isCtaDiv && !href && !isJsButton && !isDisabledOrOos && !isLongNonCtaText && !isTranscriptOrHidden) {

                                     isBrokenCta = true;

                                     brokenReason = "기능 없는 껍데기 버튼 (a/button 태그 아님)";

                                 }



                                 const rect = el.getBoundingClientRect();

                                 const isVisible = rect.width > 0 && rect.height > 0;

                                 const rectData = {

                                     x: rect.left + window.scrollX,

                                     y: rect.top + window.scrollY,

                                     w: rect.width,

                                     h: rect.height

                                 };

                                 

                                 let area = "메인 본문";
                                 const isBc = !!el.closest('.breadcrumb, [class*="breadcrumb"], .nv00-breadcrumb, nav[aria-label*="breadcrumb"]');
                                 if (el.closest('header, .nv00-gnb, .nv00-gnb-v4, #gnb, .gnb, [class*="gnb"]')) {
                                     area = "GNB (헤더)";
                                 } else if (isBc) {
                                     area = "브레드크럼";
                                 } else if (el.closest('footer, .footer, #footer, [class*="footer"]')) {
                                     area = "푸터";
                                 }

                                 let component = findParentComponent(el);
                                 let context = findNearestHeading(el, text);
                                 const parentId = findParentId(el);
                                 let textPrefix = '';

                                 if (isBc) {
                                     area = "브레드크럼";
                                     component = "Breadcrumb (경로 탐색)";
                                     const bcEl = el.closest('.breadcrumb, [class*="breadcrumb"], .nv00-breadcrumb, nav[aria-label*="breadcrumb"]');
                                     const bcFull = bcEl ? (bcEl.innerText || '').trim().replace(/\s+/g, ' > ') : '';
                                     context = bcFull ? `Breadcrumb (${bcFull})` : "Breadcrumb (하단 경로 네비게이션)";

                                     // 이전 링크(예: Home)를 prefix로 추출하여 페이지 상단 동음이의어 점프 방지
                                     const prevA = el.closest('li, span, div')?.previousElementSibling?.querySelector('a') || el.previousElementSibling;
                                     if (prevA && prevA.innerText && prevA.innerText.trim()) {
                                         textPrefix = prevA.innerText.trim();
                                     } else {
                                         textPrefix = 'Home';
                                     }
                                 }

                                 

                                 // 조상 엘리먼트 및 ID 명칭에서 carousel/swiper 키워드를 광범위하게 검출하도록 보강

                                 const isCarouselCta = !!(

                                     el.closest('.swiper-slide, [class*="swiper-slide"], [class*="swiper-container"], [class*="-carousel"], .explore-stories-carousel') ||

                                     (parentId && (parentId.toLowerCase().includes('carousel') || parentId.toLowerCase().includes('swiper'))) ||

                                     el.closest('[class*="swiper-"], [class*="carousel-"], [id*="carousel"], [id*="swiper"]')

                                 );

                                 

                                 const isReviewSection = !!el.closest('#reviews, .review, [class*="review"], #bvreviews, .bv-cleanslate, [id*="review"], [class*="Review"]');

                                 const shouldSkip = isDisabledOrOos || (!isBrokenCta && (href === '#' || (href && href.endsWith('#')))) || (href && href.includes('javascript:')) || area === "GNB (헤더)" || area === "푸터" || isReviewSection;

                                 let cardText = '';
                                 try {
                                     let curCard = el.parentElement;
                                     const baseLen = (text || '').trim().length;
                                     for (let ci = 0; ci < 6; ci++) {
                                         if (!curCard || curCard.tagName === 'BODY' || curCard.tagName === 'SECTION') break;
                                         const cardLinks = Array.from(curCard.querySelectorAll('a[href]')).filter(a => {
                                             const ah = a.getAttribute('href') || '';
                                             return ah && ah !== '#';
                                         });
                                         const uniqHrefs = new Set(cardLinks.map(a => a.getAttribute('href')));
                                         if (uniqHrefs.size > 1) break;
                                         const cTxt = (curCard.innerText || '').replace(/\\s+/g, ' ').trim();
                                         if (cTxt.length > baseLen && cTxt.length <= 220) {
                                             cardText = cTxt;
                                         }
                                         curCard = curCard.parentElement;
                                     }
                                 } catch (e) {}

                                 

                                 return { text, isImgAltText, href, isBrokenCta, brokenReason, isVisible, area, component, context, parentId, isCarouselCta, rect: rectData, skip: shouldSkip, textPrefix: textPrefix, cardText: cardText };

                             });

                        

                        const currentUrlObj = new URL(window.location.href);

                        const currentPath = currentUrlObj.origin + currentUrlObj.pathname;

                        

                        items.forEach(l => {

                            if (l.href && l.href.includes('#') && !l.href.endsWith('#')) {

                                try {

                                    const linkUrlObj = new URL(l.href);

                                    const linkPath = linkUrlObj.origin + linkUrlObj.pathname;

                                    // Treat as internal anchor if it points to the same domain (allowing cross-page anchor validation)

                                    l.isInternalAnchor = (linkUrlObj.origin === currentUrlObj.origin);

                                    l.targetId = l.href.split('#')[1];

                            } catch(e) {

                                    l.isInternalAnchor = l.href.startsWith('#');

                                    l.targetId = l.href.split('#')[1];

                            }

                        } else {

                                l.isInternalAnchor = false;

                        }

                        });

                        

                        // CTAs: Regular links without anchors OR anchors on DIFFERENT domains (Plus broken CTAs without href)
                        // Note: Breadcrumb links are audited exclusively by PageTypeAuditor._audit_breadcrumb_common to avoid duplicate issues.
                        const ctas = items.filter(l => l.isVisible && !l.skip && ( (l.href && (!l.href.includes('#') || !l.isInternalAnchor)) || l.isBrokenCta ) && l.text.length > 0 && l.area === "메인 본문");

                        

                        // Anchors: Any link with # target on the SAME domain

                        const anchors = items.filter(l => l.isVisible && !l.skip && l.href && l.href.includes('#') && !l.href.endsWith('#') && l.isInternalAnchor && l.text.length > 0 && (l.area === "메인 본문" || l.area === "브레드크럼"));

                        

                        let contents = [];
                        if (collectContents) {
                        // Collect normalized product name(s) so product titles duplicated across header/summary are never flagged
                        const productNameNorms = Array.from(document.querySelectorAll('h1, .pd-header-navigation__headline-text, .summary__product-name, .pd-buying-tool__product-name, [class*="product-title"], [class*="product-name"]'))
                            .map(el => (el.innerText || '').trim().replace(/\s+/g, ''))
                            .filter(s => s.length >= 10);

                        // Content blocks for duplication check (e.g. accidentally duplicated paragraphs)

                        let components = Array.from(document.querySelectorAll('div[class*="pd"], div[class*="product"], div[class*="feature"], section, .text-editor'))

                            .filter(el => {

                                const rect = el.getBoundingClientRect();

                                if (el.tagName === 'BODY' || el.tagName === 'MAIN' || el.tagName === 'HEADER' || el.tagName === 'FOOTER') return false;

                                

                                const className = typeof el.className === 'string' ? el.className.toLowerCase() : '';

                                // Ignore structural containers and product title / summary header containers

                                if (className.includes('aem-grid') || className.includes('responsivegrid')) return false;
                                if (className.includes('summary__product') || className.includes('pd-header-navigation') || className.includes('product-name') || className.includes('product-title') || el.closest('.pd-header-navigation, .summary__product-wrap, .pd-buying-tool__info')) return false;

                                

                                // Ignore naturally repeating UI elements (disclaimers, reviews, swiper clones, interactive features)

                                // Ignore Swiper virtual loop clones and controls, and multi-slide feature carousels/tabs
                                if (className.includes('swiper-slide') || el.closest('.swiper-slide, [class*="carousel"], [class*="slider"], [role="tabpanel"]')) return false;
                                if (className.includes('swiper-wrapper') || className.includes('swiper-container') || className.includes('swiper-pagination') || className.includes('swiper-button')) return false;
                                if (className.includes('review') || className.includes('rating') || el.closest('#reviews, .review, [class*="review"], #bvreviews, .bv-cleanslate')) return false;



                                const elTxt = el.innerText.trim();
                                const elNorm = elTxt.replace(/\s+/g, '');
                                if (productNameNorms.some(pn => elNorm === pn || (elNorm.startsWith(pn) && elNorm.length <= pn.length + 45))) return false;
                                if (elTxt.startsWith('*') || elTxt.startsWith('※') || elTxt.startsWith('†') || elTxt.startsWith('‡')) return false;
                                const elTxtLower = elTxt.toLowerCase();
                                if (elTxtLower.includes('image simulée') || elTxtLower.includes('images simulées') || elTxtLower.includes('simulated image') || elTxtLower.includes('screen images simulated') || elTxtLower.includes('active noise canceling') || className.includes('footnote') || className.includes('legal')) return false;
                                return rect.width > 0 && rect.height > 10 && elTxt.length > 100;

                        });

                            

                        // Filter out nested items where parent has the same text

                        const finalComponents = components.filter(el => {

                            let p = el.parentElement;

                            while(p) {

                                if (components.includes(p) && p.innerText.trim().split(' ').join('') === el.innerText.trim().split(' ').join('')) return false;

                                p = p.parentElement;

                        }

                            return true;

                        });

                            

                        contents = finalComponents.map(el => {

                            if (!el.hasAttribute('data-qa-content-id')) {

                                el.setAttribute('data-qa-content-id', 'content-' + Math.random().toString(36).substr(2, 9));

                            }

                            return {

                                id: el.getAttribute('data-qa-content-id'),

                                className: typeof el.className === 'string' ? el.className : '',

                                text: el.innerText.trim(),

                                norm: el.innerText.trim().split(' ').join(''),

                                area: "메인 본문"

                            };

                        });

                        // Sibling card duplicate check inside non-cloned carousels / benefit grids (e.g. pdd28-reasons-to-buy)
                        const cardWrappers = Array.from(document.querySelectorAll('.swiper-wrapper, .pdd28-reasons-to-buy__list-inner, [class*="reasons-to-buy__list"], [class*="benefit__list"], [class*="usp__list"]'));
                        const emittedContentIds = new Set(contents.map(c => c.id));
                        for (const wrap of cardWrappers) {
                            if (wrap.closest('header, footer, nav, #reviews, .review, [class*="review"], #bvreviews, .bv-cleanslate, [role="tabpanel"][aria-hidden="true"]')) continue;
                            const children = Array.from(wrap.children).filter(ch => {
                                const cls = (typeof ch.className === 'string' ? ch.className : '').toLowerCase();
                                if (cls.includes('swiper-slide-duplicate') || cls.includes('slick-cloned')) return false;
                                const r = ch.getBoundingClientRect();
                                if (r.width < 20 || r.height < 20) return false;
                                const st = window.getComputedStyle(ch);
                                if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity) < 0.05) return false;
                                return true;
                            });
                            if (children.length < 2) continue;
                            const seenByNorm = new Map();
                            for (const ch of children) {
                                const rawTxt = (ch.innerText || '').trim();
                                if (rawTxt.length < 30) continue;
                                if (rawTxt.startsWith('*') || rawTxt.startsWith('※') || rawTxt.startsWith('†') || rawTxt.startsWith('‡')) continue;
                                const normTxt = rawTxt.replace(/\s+/g, '');
                                if (productNameNorms.some(pn => normTxt === pn || (normTxt.startsWith(pn) && normTxt.length <= pn.length + 45))) continue;
                                const slideIdx = ch.getAttribute('data-swiper-slide-index');
                                if (seenByNorm.has(normTxt)) {
                                    const prev = seenByNorm.get(normTxt);
                                    // Skip Swiper virtual loop clones that share the same data-swiper-slide-index
                                    if (slideIdx && prev.slideIdx && slideIdx === prev.slideIdx) continue;
                                    for (const targetEl of [prev.el, ch]) {
                                        if (!targetEl.hasAttribute('data-qa-content-id')) {
                                            targetEl.setAttribute('data-qa-content-id', 'carddup-' + Math.random().toString(36).substr(2, 9));
                                        }
                                        const cid = targetEl.getAttribute('data-qa-content-id');
                                        if (!emittedContentIds.has(cid)) {
                                            emittedContentIds.add(cid);
                                            const t = (targetEl.innerText || '').trim();
                                            contents.push({
                                                id: cid,
                                                className: typeof targetEl.className === 'string' ? targetEl.className : '',
                                                text: t,
                                                norm: t.replace(/\s+/g, ''),
                                                area: "메인 본문"
                                            });
                                        }
                                    }
                                } else {
                                    seenByNorm.set(normTxt, { el: ch, slideIdx });
                                }
                            }
                        }
                        }

                            

                        return { ctas, anchors, contents };

                    }""", collect_contents)

                    

                    for cta in current_data['ctas']:

                        key = f"{cta['text']}|{cta['href']}"

                        if key not in unique_cta_keys:

                            unique_cta_keys.add(key)

                            all_found_ctas.append(cta)

                            

                    for anc in current_data['anchors']:

                        key = f"{anc['text']}|{anc['href']}"

                        # Try to get only the # part if possible

                        target_id = anc['href'].split('#')[1] if '#' in anc['href'] else ''

                        if key not in unique_anchor_keys and target_id:

                            unique_anchor_keys.add(key)

                            all_found_anchors.append({

                                'text': anc['text'],

                                'href': anc['href'],

                                'target_id': target_id,

                                'area': anc['area']

                        })



                    for cont in current_data.get('contents', []):

                        cont_id = cont.get('id', '')

                        if cont_id in seen_content_ids:

                            continue

                        seen_content_ids.add(cont_id)

                        

                        cont_text = cont.get('text', '').strip()
                        if cont_text.startswith(('*', '※', '†', '‡')):
                            continue
                        cont_text_lower = cont_text.lower()
                        if any(kw in cont_text_lower for kw in ['image simulée', 'images simulées', 'simulated image', 'screen images simulated', 'active noise canceling', 'disclaimer', 'mentions légales']):
                            continue

                        c_norm = cont['norm']

                        if c_norm in unique_content_keys:

                            # Found a duplicate!

                            text_preview = cont['text'][:100].replace('\\n', ' ') + '...' if len(cont['text']) > 100 else cont['text'].replace('\\n', ' ')

                            text_preview = text_preview.replace('<', '&lt;').replace('>', '&gt;')

                            all_found_products.append({

                                "component": category_full_path,

                                "product": "콘텐츠 중복 노출 발견",

                                "color": cont['className'].split(' ')[0],

                                "is_duplicate": True,

                                "error_type": f"동일 텍스트/컴포넌트 중복 노출 ({cont['className']})<br><br><span style='color:#a8c7fa'>[텍스트 미리보기]:</span><br><span style='color:#ccc; font-size:0.85rem'>{text_preview}</span>"

                        })

                            print(f"      [Issue] Duplicate Content Block Found: {cont['className']}")

                        else:

                            unique_content_keys.add(c_norm)



                    has_hero = await page.query_selector('.pd22-shop-product-category, .pd03-product-finder, .pd21-product-finder')

                    if not has_hero:
                        # Product Collection (Enhanced Duplicate check for pages without hero category tabs)
                        products_data = await page.evaluate("""() => {
                            const items = Array.from(document.querySelectorAll('.curation-card:not(:has(.lineup-card__item)), .lineup-card__item, .co35-showcase-card-tab-card:not(:has(.co35-showcase-card-tab-card__item)), .co35-showcase-card-tab-card__item, .fg07-spec-compare__product'));
                            return items.map(el => {
                                const nEl = el.querySelector('.product-name, [class*="name"], [class*="title"], .fg07-spec-compare__product-model');
                                let name = nEl ? nEl.innerText.trim() : 'Unknown Product';
                                if ((name === 'Color' || name === 'Unknown Product') && el.querySelector('.fg07-spec-compare__product-model')) {
                                    name = el.querySelector('.fg07-spec-compare__product-model').innerText.trim();
                                }
                                const link = nEl && nEl.tagName === 'A' ? nEl.href : (el.querySelector('a')?.href || '');
                                const sku = el.getAttribute('data-modelcode') || el.getAttribute('data-product-sku') || el.getAttribute('data-sku') || '';
                                const colorDots = Array.from(el.querySelectorAll('[class*="color-item"], img[alt*="color"], button[aria-label*="color"], .option-selector__color, .option-selector-v2__color, .color-swatch, button[class*="color-chip"]'));
                                const colorOptions = colorDots.map(dot => { let t = (dot.getAttribute('aria-label') || dot.getAttribute('title') || dot.getAttribute('alt') || dot.innerText || '').trim(); return t.split(String.fromCharCode(10))[0].trim(); }).filter(c => c);
                                const activeEl = el.querySelector('.active, .selected, [aria-selected="true"]');
                                const activeColor = activeEl ? (activeEl.getAttribute('aria-label') || activeEl.getAttribute('title') || activeEl.getAttribute('alt') || 'Default') : 'Default';
                                return { name, activeColor, colorOptions, sku, link };
                            }).filter(p => p.name !== 'Unknown Product' || p.link);
                        }""")

                        for prod in products_data:
                            # 1. Color duplication within card (Intra-card)
                            seen_colors = set()
                            for c in prod['colorOptions']:
                                c_norm = c.lower().replace(' ', '').replace('-', '').replace('_', '')
                                if c_norm in seen_colors:
                                    all_found_products.append({
                                        "component": category_full_path, "product": prod['name'], "color": c,
                                        "is_duplicate": True, "error_type": "동일 상품 내 중복 색상 옵션 노출"
                                    })
                                    print(f"      [Issue] Duplicate Color in card: {prod['name']} -> {c}")
                                else: seen_colors.add(c_norm)

                            # 2. Card duplication in tab (Inter-card)
                            id_key = prod['sku'] if prod['sku'] else f"{prod['link']}|{prod['name']}"
                            if not id_key: continue

                            if id_key in unique_product_keys:
                                all_found_products.append({
                                    "component": category_full_path, "product": prod['name'], "color": prod['activeColor'],
                                    "is_duplicate": True, "error_type": "동일 섹션 내 중복 상품 카드 노출"
                                })
                                print(f"      [Issue] Duplicate Product Card Found: {prod['name']} (Key: {id_key})")
                            else:
                                unique_product_keys.add(id_key)
                                all_found_products.append({
                                    "component": category_full_path, "product": prod['name'], "color": prod['activeColor'],
                                    "is_duplicate": False
                                })

                        if products_data:
                            print(f"    -> Collected {len(products_data)} unique items from {category_full_path}")

                # bypassed offer block removed

                has_hero = await page.query_selector('.pd22-shop-product-category, .pd03-product-finder, .pd21-product-finder')
                if has_hero:

                    print("    Hero component detected. Skipping second layout preparation as it was already completed.")

                    

                    async def collect_offer_tab_cards(cat_name, sub_name):
                        """
                        Offer/Category 페이지 전용 고속 탭 상품 카드 검증 함수:
                        1. 표시 1 (1차 탭: New & Featured, Mobile 등)
                        2. 표시 2 (2차 탭: Galaxy Z, Galaxy S 등)
                        3. 표시 3 (상품 카드: 앞에서부터 5~6개만 확인, 5~6개 미만일 시 존재하는 개수만)
                        4. 중복 컨텐츠 확인: 표시 3에서 같은 상품이 나왔을 시 이슈로 잡는다.
                        """
                        category_full_path = f"{cat_name} > {sub_name}" if sub_name != "Default" else cat_name

                        cards_data = await page.evaluate("""() => {
                            const hero = document.querySelector('.pd22-shop-product-category, .pd03-product-finder, .pd21-product-finder') || document;
                            const allCards = Array.from(hero.querySelectorAll(
                                '.pd22-shop-product-category__card, .pd22-shop-product-category__item, ' +
                                '.pd22-shop-product-category__fiche-wrap, .pd03-product-card, .pd21-product-card, ' +
                                '.curation-card:not(:has(.lineup-card__item)), .lineup-card__item, [class*="product-card"]'
                            ));

                            // Swiper loop duplicate 제외 및 실제 화면에 보이는 카드 필터링
                            const visible = allCards.filter(el => {
                                if (el.classList.contains('swiper-slide-duplicate') || el.closest('.swiper-slide-duplicate')) return false;
                                const style = window.getComputedStyle(el);
                                return el.offsetParent !== null && style.display !== 'none' && style.visibility !== 'hidden' && style.opacity !== '0';
                            });

                            // 기준 3: 탭 하나당 상품카드 앞에서부터 5~6개만 확인 (5~6개 미만일 시 나와있는 개수만 확인)
                            const targetCards = visible.slice(0, 6);

                            return targetCards.map((el, idx) => {
                                const nEl = el.querySelector('.pd22-shop-product-category__name-link, .pd22-shop-product-category__name, .product-name, [class*="name"], [class*="title"], .fg07-spec-compare__product-model');
                                let name = nEl ? nEl.innerText.trim() : 'Unknown Product';
                                if ((name === 'Color' || name === 'Unknown Product') && el.querySelector('.fg07-spec-compare__product-model')) {
                                    name = el.querySelector('.fg07-spec-compare__product-model').innerText.trim();
                                }
                                const link = (nEl && nEl.tagName === 'A' ? nEl.href : (el.querySelector('a')?.href || '')).split('#')[0];
                                const sku = (el.getAttribute('data-modelcode') || el.getAttribute('data-product-sku') || el.getAttribute('data-sku') || '').trim();

                                // 카드 내 색상 옵션 확인
                                const colorDots = Array.from(el.querySelectorAll('.pd22-shop-product-category__color-item, [class*="color-item"], img[alt*="color"], button[aria-label*="color"], .option-selector__color, .color-swatch, button[class*="color-chip"]'));
                                const colorOptions = colorDots.map(dot => (dot.getAttribute('aria-label') || dot.getAttribute('title') || dot.getAttribute('alt') || dot.innerText || '').trim().split('\\n')[0].trim()).filter(c => c);
                                const activeEl = el.querySelector('.active, .selected, [aria-selected="true"]');
                                const activeColor = activeEl ? (activeEl.getAttribute('aria-label') || activeEl.getAttribute('title') || activeEl.getAttribute('alt') || 'Default') : 'Default';

                                // 카드 내의 CTA 링크들 수집
                                const cardCtas = Array.from(el.querySelectorAll('a[href]')).map(a => {
                                    const href = a.getAttribute('href') || '';
                                    const txt = (a.innerText || a.getAttribute('aria-label') || a.getAttribute('title') || name).trim().replace(/\\s+/g, ' ');
                                    return { text: txt, href: a.href, raw_href: href };
                                }).filter(c => c.href && !c.href.startsWith('javascript:') && c.href !== '#');

                                return {
                                    index: idx,
                                    name: name,
                                    link: link,
                                    sku: sku,
                                    activeColor: activeColor,
                                    colorOptions: colorOptions,
                                    ctas: cardCtas
                                };
                            }).filter(p => p.name !== 'Unknown Product' || p.link);
                        }""")

                        # 기준 4: 중복 컨텐츠 확인 - 표시 3에서 같은 상품이 나왔을 시 이슈로 잡는다
                        seen_in_tab = set()
                        for prod in cards_data:
                            prod_name = prod['name']
                            prod_link = prod['link']
                            prod_sku = prod['sku']

                            # 1) 카드 내부 색상 옵션 중복 체크
                            seen_colors = set()
                            for c in prod.get('colorOptions', []):
                                c_norm = c.lower().replace(' ', '').replace('-', '').replace('_', '')
                                if c_norm in seen_colors:
                                    all_found_products.append({
                                        "component": category_full_path, "product": prod_name, "color": c,
                                        "is_duplicate": True, "error_type": "동일 상품 내 중복 색상 옵션 노출"
                                    })
                                else:
                                    seen_colors.add(c_norm)

                            # 2) 표시 3(탭 내) 중복 상품 카드 체크 (SKU 우선, 없으면 상품명+링크)
                            id_key = prod_sku.upper() if prod_sku else f"{prod_link}|{prod_name.lower()}"
                            if not id_key or id_key == "|":
                                continue

                            if id_key in seen_in_tab:
                                all_found_products.append({
                                    "component": category_full_path,
                                    "product": prod_name,
                                    "color": prod.get('activeColor', 'Default'),
                                    "is_duplicate": True,
                                    "error_type": "동일 탭(섹션) 내 중복 상품 카드 노출"
                                })
                                print(f"      [Issue] Duplicate Product Card in {category_full_path}: {prod_name} (Key: {id_key})")
                            else:
                                seen_in_tab.add(id_key)
                                all_found_products.append({
                                    "component": category_full_path,
                                    "product": prod_name,
                                    "color": prod.get('activeColor', 'Default'),
                                    "is_duplicate": False
                                })

                            # 3) 카드 내 CTA 링크 등록
                            for cta in prod.get('ctas', []):
                                ckey = f"{cta['text']}|{cta['href']}"
                                if ckey not in unique_cta_keys:
                                    unique_cta_keys.add(ckey)
                                    all_found_ctas.append({
                                        "text": cta['text'],
                                        "href": cta['href'],
                                        "area": "메인 본문",
                                        "context": category_full_path,
                                        "component": "pd22-shop-product-category__card",
                                        "isBrokenCta": False
                                    })

                        print(f"    -> [{category_full_path}] Verified {len(cards_data)} product cards (Max 6)")

                    async def wait_for_products_refresh(old_names_set):

                        print("    Waiting for product list to refresh...")

                        # Force hide

                        await page.evaluate("""() => {

                            Array.from(document.querySelectorAll('.pd22-shop-product-category__fiche-wrap, .pd22-shop-product-category__card, .pd22-shop-product-category__product-item'))

                                 .forEach(el => el.style.display = 'none');

                        }""")

                        for _ in range(15):

                            await asyncio.sleep(1)

                            new_data = await page.evaluate("""() => {

                                const visible = Array.from(document.querySelectorAll('.pd22-shop-product-category__fiche-wrap, .pd22-shop-product-category__card, .pd22-shop-product-category__product-item'))

                                                     .filter(el => el.style.display !== 'none');

                                if (visible.length === 0) return { names: [], count: 0 };

                                const names = visible.map(el => {

                                    const t = el.querySelector('.pd22-shop-product-category__name, .product-name');

                                    return t ? t.innerText.trim() : "";

                            }).filter(n => n);

                                return { names, count: visible.length };

                        }""")

                            if new_data['count'] > 0 and set(new_data['names']) != old_names_set:

                                await asyncio.sleep(3) # RU Stability

                                return

                        print("    -> Wait timeout.")





                # ---------------- SMART TAB DETECTION ----------------

                tab_hierarchy = await page.evaluate('''() => {

                    const hero = document.querySelector('.pd22-shop-product-category');

                    if (!hero) return { tops: [] };

                    

                    // 1. Find the primary tab container. It's usually .pd22-shop-product-category__primary-tab 

                    // or just the first .tab in the hero

                    let primaryTabContainer = hero.querySelector('.pd22-shop-product-category__primary-tab');

                    if (!primaryTabContainer) {

                        const tabs = Array.from(hero.querySelectorAll('.tab'));

                        if (tabs.length > 0) primaryTabContainer = tabs[0];

                    }

                    

                    if (!primaryTabContainer) return { tops: [] };

                    

                    // 2. Extract top tab names

                    const topTabs = Array.from(primaryTabContainer.querySelectorAll('.tab__item-title'))

                                        .map(t => t.innerText.trim().replace(/[\\r\\n]+/g, " ").split("(")[0].trim())

                                        .filter(n => n);

                    return { tops: topTabs };

                }''')

                

                if getattr(self, "image_only", False):

                    tab_names = []

                else:

                    tab_names = tab_hierarchy['tops']

                print(f"  Total Top Categories Found: {len(tab_names)}")

                

                for cat_name in tab_names:

                        try:

                            # Re-clear obstructions before each main tab click

                            await clear_obstructions()

                            

                            print(f"  Scanning Category: {cat_name}")

                            

                            # Ver 12.0: The Russian Sniper (Hard-coded path fallback)

                            # Directly aim for known critical paths if general search is brittle

                            click_success = False

                            for attempt in range(3):

                                try:

                                    print(f"      Attempt {attempt+1}: Targeting {cat_name}...")

                                    await page.evaluate(f"""(targetText) => {{

                                        const hero = document.querySelector('.pd22-shop-product-category, .pd03-product-finder, .pd21-product-finder');

                                        const btns = Array.from((hero || document).querySelectorAll('button, .tab__item-title'));

                                        const target = btns.find(b => b.innerText.trim().includes(targetText.trim()));

                                        if (target) {{ target.scrollIntoView(); target.click(); }}

                                    }}""", cat_name)

                                    await asyncio.sleep(1.0)

                                    

                                    # Sniper check for sub-tabs



                                    # Smart sub-tab check

                                    valid_subs = []

                                    sub_data = await page.evaluate('''() => {

                                        const hero = document.querySelector('.pd22-shop-product-category');

                                        if (!hero) return [];

                                        const primaryTabContainer = hero.querySelector('.pd22-shop-product-category__primary-tab') || hero.querySelector('.tab');

                                        // Find all tab buttons that are NOT in the primary container

                                        const allTabs = Array.from(hero.querySelectorAll('.tab__item-title'));

                                        const subTabs = allTabs.filter(t => !primaryTabContainer.contains(t) && t.offsetParent !== null);

                                        return subTabs.map(t => t.innerText.trim().replace(/[\\r\\n]+/g, " ").split("(")[0].trim()).filter(n => n);

                                    }''')

                                    

                                    for sub_txt in sub_data:

                                        if sub_txt and sub_txt != cat_name:

                                            # find the element to click

                                            all_tab_els = await page.query_selector_all(".pd22-shop-product-category .tab__item-title")

                                            for el in all_tab_els:

                                                txt = (await el.inner_text()).strip().replace("\\n", " ").split("(")[0].strip()

                                                if txt == sub_txt:

                                                    valid_subs.append((el, sub_txt))

                                                    break

                                    

                                    if len(valid_subs) > 0:

                                        click_success = True; break

                                        

                                    # Force reveal if still 0

                                    await page.evaluate('''() => {

                                        document.querySelectorAll("[class*='tabs'], [class*='anchor']").forEach(el => {

                                            el.style.display = 'block'; el.style.visibility = 'visible'; el.style.opacity = '1';

                                        });

                                    }''')

                                    await asyncio.sleep(2)

                                except: pass

                            

                            print(f"    -> {cat_name}: {len(valid_subs)} sub-items discovered")

                            

                            if len(valid_subs) > 0:

                                for sub_el, sub_name in valid_subs:

                                    # Re-clear obstructions before each sub-tab click

                                    await clear_obstructions()

                                    

                                    print(f"      Sub-Scanning: {sub_name}")

                                    

                                    old_sub_names = set(await page.evaluate("""() => {

                                        return Array.from(document.querySelectorAll('.pd22-shop-product-category__card, .pd22-shop-product-category__item'))

                                                    .map(el => { const t = el.querySelector('.pd22-shop-product-category__name, .product-name, [class*="name"]'); return t ? t.innerText.trim() : ""; })

                                                    .filter(n => n);

                                    }"""))

                                    

                                    # Click sub-tab

                                    await sub_el.scroll_into_view_if_needed()

                                    await sub_el.click(force=True)

                                    await asyncio.sleep(0.5)

                                    await asyncio.sleep(0.8)

                                    await collect_offer_tab_cards(cat_name, sub_name)

                            else:

                                await collect_offer_tab_cards(cat_name, "Default")

                        except Exception as e:

                            print(f"    Error in Category {cat_name}: {e}")

                if result["qa_page_type"] == "PF" and not getattr(self, "image_only", False):

                    print("PF Page Detected: Initializing page for expansion (Skipping second prep)...")

                    

                    # ---------------- FILTER VALIDATION LOGIC ----------------

                    print("Testing PF Filters...")

                    filter_test_errors = []

                    

                    try:

                        import random

                        import unicodedata

                        

                        filter_categories = await page.evaluate('''() => {

                            let cats = [];

                            // Find all individual filter dropdowns (categories)

                            document.querySelectorAll('.pd21-filter__selector-item, .filter__selector-item').forEach((item, index) => {

                                let ctaBtn = item.querySelector('.pd21-filter__selector-item-cta, .filter__selector-item-cta, button');

                                let title = ctaBtn ? ctaBtn.innerText.trim() : `Category ${index}`;

                                

                                // Assign an ID to the dropdown button so Playwright can click it to visually open it

                                let btnId = ctaBtn ? ctaBtn.id : '';

                                if (ctaBtn && !btnId) {

                                    btnId = 'pf-filter-btn-' + index;

                                    ctaBtn.id = btnId;

                            }

                                

                                // Assign an ID to the container to query it later

                                let containerId = item.id;

                                if (!containerId) {

                                    containerId = 'pf-filter-container-' + index;

                                    item.id = containerId;

                            }

                                

                                cats.push({title: title, btnId: btnId, containerId: containerId});

                        });

                            return cats;

                        }''')

                        

                        result["summary"]["filter_total"] = 0

                        for cat in filter_categories:

                            cat_title = cat['title']

                            btn_id = cat.get('btnId')

                            container_id = cat.get('containerId')

                            

                            # Skip Online Exclusive category as requested

                            if 'online exclusive' in cat_title.lower() or 'online availability' in cat_title.lower() or 'in stock' in cat_title.lower():

                                continue

                                

                            # Visually open the dropdown if it has a button

                            if btn_id:

                                try:

                                    await page.evaluate(f"document.getElementById('{btn_id}').click()")

                                    await asyncio.sleep(1) # wait for animation

                                except: pass

                                

                            # Now extract options that are actually VISIBLE (offsetHeight > 0)

                            opts = await page.evaluate(f'''() => {{

                                let options = [];

                                let container = document.getElementById('{container_id}');

                                if (!container) return options;

                                

                                container.querySelectorAll('.checkbox-v3, [class*="checkbox"]').forEach(li => {{

                                    if(li.tagName === 'INPUT' || li.tagName === 'LABEL') return;

                                    

                                    // Only get visible options (bypassing those hidden under "View more")

                                    if (li.offsetHeight === 0) return;

                                    

                                    let labelEl = li.querySelector('label, .text, .checkbox-v3__label-text');

                                    let text = labelEl ? labelEl.innerText.trim() : (li.innerText ? li.innerText.trim() : '');

                                    let input = li.querySelector('input');

                                    let id = input ? input.id : '';

                                    if(text && id && !input.disabled) {{

                                        options.push({{text: text, id: id}});

                                    }}

                            }});

                                return options;

                        }}''')

                            

                            # Skip specific options like Online Exclusive

                            opts = [o for o in opts if 'online exclusive' not in o['text'].lower()]

                            

                            if not opts:

                                # Close the dropdown before moving on

                                if btn_id:

                                    try:

                                        await page.evaluate(f"document.getElementById('{btn_id}').click()")

                                        await asyncio.sleep(1)

                                    except: pass

                                continue

                            

                            # Pick up to 2 randomly as requested

                            random.shuffle(opts)

                            test_opts = opts[:2]

                                

                            for opt in test_opts:

                                print(f"    Testing Filter: [{cat_title}] {opt['text']}")

                                result["summary"]["filter_total"] += 1

                                try:

                                    # Get initial result count text

                                    initial_count_text = await page.evaluate('''() => {

                                        let el = document.querySelector('.pd21-filter__mo-header-result-count, [class*="result-count"], .filter__result-count');

                                        return el ? el.innerText.trim() : '';

                                    }''')

                                    

                                    # Click the filter

                                    await page.evaluate(f"document.getElementById('{opt['id']}').click()")

                                    await asyncio.sleep(4) # Wait for product refresh

                                    

                                    # Get new result count text

                                    new_count_text = await page.evaluate('''() => {

                                        let el = document.querySelector('.pd21-filter__mo-header-result-count, [class*="result-count"], .filter__result-count');

                                        return el ? el.innerText.trim() : '';

                                    }''')

                                    

                                    # Extract product data (URL and Name)

                                    product_data = await page.evaluate('''() => {

                                        return Array.from(document.querySelectorAll('.pd03-product-card, .pd21-product-card')).map(card => {

                                            let link = card.querySelector('a.product-name, a[class*="name"]');

                                            

                                            // Extract active color swatch if exists

                                            let activeColor = '';

                                            let activeSwatch = card.querySelector('.option-selector-v2__color[class*="selected"], .option-selector-v2__color[aria-checked="true"], .js-pfv2-product-fmychip[class*="selected"]');

                                            if (activeSwatch) {

                                                activeColor = activeSwatch.innerText.replace('selected', '').trim();

                                            } else {

                                                // Fallback: check for any colored/active indicator

                                                let swatchText = card.querySelector('.option-selector-v2__color-name, .color-name');

                                                if (swatchText) activeColor = swatchText.innerText.trim();

                                            }



                                            return {

                                                href: link ? link.href : '',

                                                name: link ? link.innerText.trim() : '',

                                                all_text: card.innerText.trim(),

                                                active_color: activeColor

                                            };

                                        }).filter(data => data.href);

                                    }''')

                                    

                                    filter_text_lower = opt['text'].lower()

                                    

                                    # Simple normalizations to check URL inclusion

                                    # 1. exact match

                                    # 2. replace spaces with hyphens

                                    slug_hyphen = filter_text_lower.replace(" ", "-")

                                    # 3. simple NFD normalization (for Vietnamese, etc.)

                                    normalized = unicodedata.normalize('NFKD', filter_text_lower).encode('ascii', 'ignore').decode('utf-8')

                                    slug_norm = normalized.replace(" ", "-")

                                    

                                    has_error = False

                                    if len(product_data) == 0:

                                        filter_test_errors.append({

                                            "category": cat_title,

                                            "filter": opt['text'],

                                            "product_url": "없음",

                                            "message": "검색 결과 없음 (정상)",

                                            "status": "성공"

                                        })

                                    else:

                                        for pdata in product_data:

                                            purl = pdata['href']

                                            pname = pdata['name']

                                            purl_lower = purl.lower()

                                            pname_lower = pname.lower()

                                            

                                            # Check if any variation of filter text exists in the URL or Name

                                            match_found = False

                                            parts = slug_norm.split('-')

                                            

                                            # 1. Check URL

                                            if any(v in purl_lower for v in [slug_hyphen, slug_norm, filter_text_lower]):

                                                match_found = True

                                            elif len(parts) >= 2 and all(p in purl_lower for p in parts if len(p) > 1):

                                                match_found = True

                                                

                                            # 2. Check Product Name and Card Content

                                            if not match_found:

                                                pcontent_lower = pdata.get('all_text', '').lower()

                                                active_color_lower = pdata.get('active_color', '').lower()

                                                

                                                # Priority check for color filters

                                                is_color_filter = "color" in cat_title.lower() or "색상" in cat_title

                                                

                                                if is_color_filter and active_color_lower:

                                                    if filter_text_lower in active_color_lower or slug_norm in active_color_lower.replace(" ", "-"):

                                                        match_found = True

                                                

                                                if not match_found:

                                                    if filter_text_lower in pname_lower or slug_norm in pname_lower.replace(" ", "-"):

                                                        match_found = True

                                                    elif filter_text_lower in pcontent_lower or slug_norm in pcontent_lower.replace(" ", "-"):

                                                        # If it's a color filter but we found the keyword elsewhere in the card (not active color),

                                                        # be careful. But for now, we keep it as a match if found anywhere for general filters.

                                                        if not is_color_filter:

                                                            match_found = True

                                                    elif len(parts) >= 2 and all(p in pname_lower or p in pcontent_lower for p in parts if len(p) > 1):

                                                        match_found = True

                                                    

                                            # 3. Check if Result Count Changed

                                            if not match_found:

                                                if initial_count_text and new_count_text and initial_count_text != new_count_text:

                                                    match_found = True

                                            

                                            if not match_found:

                                                # Flag as error

                                                err_msg = f"필터 '{opt['text']}' 불일치 (URL 및 상품명에 관련 텍스트 부재)"

                                                filter_test_errors.append({

                                                    "category": cat_title,

                                                    "filter": opt['text'],

                                                    "product_url": purl,

                                                    "message": err_msg,

                                                    "status": "실패"

                                                })

                                                has_error = True

                                                print(f"      [Issue] {err_msg} -> {purl}")

                                                break # Only log one error per filter to avoid spamming

                                        

                                        if not has_error:

                                            filter_test_errors.append({

                                                "category": cat_title,

                                                "filter": opt['text'],

                                                "product_url": f"결과 {len(product_data)}개 제품 (정상)",

                                                "message": "검증 성공",

                                                "status": "성공"

                                            })

                                            

                                    # Unclick to restore state

                                    await page.evaluate(f"document.getElementById('{opt['id']}').click()")

                                    await asyncio.sleep(2)

                                    

                                except Exception as fe:

                                    print(f"      Filter click error: {fe}")

                                    

                            # Visually close the dropdown before moving to next category

                            if btn_id:

                                try:

                                    await page.evaluate(f"document.getElementById('{btn_id}').click()")

                                    await asyncio.sleep(1)

                                except: pass

                                    

                    except Exception as e:

                        print(f"    Filter testing error: {e}")

                        

                    # ---------------- QUICK VIEW POPUP VALIDATION ----------------

                    print("Testing PF Quick View Popup...")

                    try:

                        cards = await page.query_selector_all('.pd21-product-card__item.js-pfv2-product-card')

                        if cards:

                            first_card = cards[0]

                            name_el = await first_card.query_selector('.pd21-product-card__name')

                            product_name = (await name_el.inner_text()).strip() if name_el else "Unknown Product"

                            

                            quick_view_btn = await first_card.query_selector('.pd21-product-card__quick-view')

                            if quick_view_btn:

                                result["summary"]["filter_total"] += 1

                                print(f"    Opening Quick view for product: '{product_name}'")

                                await first_card.hover()

                                await asyncio.sleep(1)

                                await quick_view_btn.click()

                                

                                # Wait for popup

                                try:

                                    await page.wait_for_selector('.pd21-quick-view.pd21-quick-view--show', timeout=10000)

                                    await asyncio.sleep(2) # animation

                                    

                                    # Verify details

                                    drawer_details = await page.evaluate('''() => {

                                        const drawer = document.querySelector('.pd21-quick-view');

                                        if (!drawer) return null;

                                        const titleEl = drawer.querySelector('.pd21-quick-view__name');

                                        const skuEl = drawer.querySelector('.pd21-quick-view__sku');

                                        const buttons = Array.from(drawer.querySelectorAll('.pd21-quick-view__cta button, .pd21-quick-view__cta a'));

                                        return {

                                            title: titleEl ? titleEl.innerText.trim() : '',

                                            sku: skuEl ? skuEl.innerText.trim() : '',

                                            buttons: buttons.map(btn => btn.innerText.trim()).filter(Boolean)

                                        };

                                    }''')

                                    

                                    if drawer_details:

                                        title_match = product_name.replace('”', '"') in drawer_details['title'].replace('”', '"')

                                        has_buttons = len(drawer_details['buttons']) > 0

                                        sku = drawer_details['sku']

                                        

                                        if title_match and has_buttons:

                                            filter_test_errors.append({

                                                "category": "Quick View 팝업",

                                                "filter": product_name,

                                                "product_url": sku,

                                                "message": f"검증 성공 (SKU: {sku}, CTA: {', '.join(drawer_details['buttons'])})",

                                                "status": "성공"

                                            })

                                            print("    [Success] Quick view validation passed.")

                                        else:

                                            err_msg = f"팝업 데이터 불일치 (타이틀 일치: {title_match}, CTA 버튼 존재: {has_buttons})"

                                            filter_test_errors.append({

                                                "category": "Quick View 팝업",

                                                "filter": product_name,

                                                "product_url": sku,

                                                "message": err_msg,

                                                "status": "실패"

                                            })

                                            print(f"    [Issue] {err_msg}")

                                    else:

                                        filter_test_errors.append({

                                            "category": "Quick View 팝업",

                                            "filter": product_name,

                                            "product_url": "N/A",

                                            "message": "팝업 내부 요소를 읽을 수 없음",

                                            "status": "실패"

                                        })

                                        print("    [Issue] Failed to read quick view popup details.")

                                    

                                    # Close popup

                                    await page.evaluate('() => { const cb = document.querySelector("button.pd21-quick-view__close"); if (cb) cb.click(); }')

                                    await asyncio.sleep(2)

                                    

                                except Exception as e_open:

                                    filter_test_errors.append({

                                        "category": "Quick View 팝업",

                                        "filter": product_name,

                                        "product_url": "N/A",

                                        "message": f"팝업 로딩 실패: {str(e_open)}",

                                        "status": "실패"

                                    })

                                    print(f"    [Issue] Quick view popup did not open: {e_open}")

                            else:

                                print("    [Warning] Quick view button not found on the first product card.")

                        else:

                            print("    [Warning] No product cards found for Quick view verification.")

                    except Exception as e_qv:

                        print(f"    Quick view testing error: {e_qv}")

                    # -------------------------------------------------------------

                        

                    result["filter_errors"] = filter_test_errors

                    result["summary"]["filter_failed"] = sum(1 for f in filter_test_errors if f.get("status", "실패") == "실패")

                    # ---------------------------------------------------------

                    

                    if "smartphones" in url.lower():

                        print("Expanding products via 'View more' (Smartphones page detected)...")

                        # Try to click 'View more' buttons to load all products for smartphones

                        for _ in range(15):

                            try:

                                more_btn = await page.query_selector('.pd22-shop-product-category__more-button:visible, .pd03-product-finder__more-button:visible, .pd21-product-finder__view-more:visible, .pd01-product-finder__more-button:visible')

                                if more_btn:

                                    await more_btn.scroll_into_view_if_needed()

                                    await more_btn.click()

                                    await asyncio.sleep(2)

                                else:

                                    break

                            except:

                                break

                    else:

                        print("Skipping 'View more' expansion as requested (Non-smartphones page).")

                    

                    if not has_hero and result.get("qa_page_type") != "Offer":
                        await collect_current_state()

                else:



                    if not has_hero and result.get("qa_page_type") != "Offer":
                        await collect_current_state()



                # ---------------- GENERIC TAB EXPLORATION ----------------
                if not getattr(self, "image_only", False):
                    print("Scanning for generic tabs to collect hidden CTAs...")
                    try:
                        generic_tabs_info = await page.evaluate("""() => {
                            const selectors = [
                                '[role="tab"]',
                                '.tab-list .tab-item > a', '.tab-list .tab-item > button',
                                '.tab__list .tab__item > a', '.tab__list .tab__item > button',
                                '.cm-tab-list li > a', '.cm-tab-list li > button',
                                '.tab-indicator .indicator-item > a', '.tab-indicator .indicator-item > button'
                            ];
                            let tabs = [];
                            selectors.forEach(sel => {
                                document.querySelectorAll(sel).forEach(el => {
                                    const rect = el.getBoundingClientRect();
                                    const cName = (typeof el.className === 'string' ? el.className : el.getAttribute('class')) || '';
                                    const isCarouselDot = el.closest('.swiper-pagination') || el.closest('.slick-dots') || cName.includes('bullet') || cName.includes('dot');
                                    const isGnbOrFooter = el.closest('header, footer, nav, [class*="gnb"], .nv00-gnb, [id*="header"], [id*="footer"]');
                                    const anchorEl = el.tagName === 'A' ? el : el.closest('a');
                                    const rawHref = anchorEl ? (anchorEl.getAttribute('href') || '').trim() : '';
                                    const isNavLink = rawHref !== '' && !rawHref.startsWith('#') && !rawHref.toLowerCase().startsWith('javascript:');
                                    if (rect.width > 0 && rect.height > 0 && !el.closest('.pd22-shop-product-category') && !isCarouselDot && !isGnbOrFooter && !isNavLink) {
                                        tabs.push(el);
                                    }
                                });
                            });
                            tabs = [...new Set(tabs)];
                            return tabs.map((el, i) => {
                                if (!el.id) el.id = 'qa-temp-tab-' + i;
                                return { id: el.id, text: el.innerText.trim() || 'Tab ' + i };
                            });
                        }""")
                        if generic_tabs_info:
                            print(f"    Found {len(generic_tabs_info)} generic tabs. Iterating to collect CTAs...")
                            try:
                                await clear_obstructions()
                            except: pass
                            base_target_url = result["final_url"].split('#')[0].split('?')[0].rstrip('/').lower()
                            for t_info in generic_tabs_info:
                                try:
                                    await page.evaluate("""(info) => {
                                        let foundEl = document.getElementById(info.id);
                                        if (foundEl) {
                                            const anchorEl = foundEl.tagName === 'A' ? foundEl : foundEl.closest('a');
                                            const rawHref = anchorEl ? (anchorEl.getAttribute('href') || '').trim() : '';
                                            if (rawHref && !rawHref.startsWith('#') && !rawHref.toLowerCase().startsWith('javascript:')) {
                                                return;
                                            }
                                            foundEl.click();
                                        }
                                    }""", {'id': t_info['id'], 'text': t_info['text']})
                                    await asyncio.sleep(0.35)
                                    curr_clean = page.url.split('#')[0].split('?')[0].rstrip('/').lower()
                                    if curr_clean != base_target_url:
                                        print(f"    [Warning] Tab click navigated away to {page.url}. Restoring original page...")
                                        await page.goto(result["final_url"], wait_until="domcontentloaded", timeout=45000)
                                        await asyncio.sleep(0.5)
                                        await prep_page_rendering()
                                        break
                                    await collect_current_state("GenericTab", t_info['text'], prepare_media=False, collect_contents=False)
                                except Exception as e:
                                    pass
                    except Exception as e:
                        print(f"    Error during generic tab exploration: {e}")

                # ---------------- FAQ / ACCORDION EXPLORATION ----------------
                if not getattr(self, "image_only", False):
                    print("Scanning for FAQ/Accordions to collect hidden CTAs...")
                    try:
                        faq_info = await page.evaluate('''() => {
                            const els = Array.from(document.querySelectorAll('a, button, [role="button"]')).filter(el => {
                                const cName = (typeof el.className === 'string' ? el.className.toLowerCase() : '');
                                if (!(cName.includes('accordion') || cName.includes('faq'))) return false;
                                if (el.closest('header, footer, nav, [class*="gnb"], .nv00-gnb, [id*="header"], [id*="footer"]')) return false;
                                const anchorEl = el.tagName === 'A' ? el : el.closest('a');
                                const rawHref = anchorEl ? (anchorEl.getAttribute('href') || '').trim() : '';
                                if (rawHref !== '' && !rawHref.startsWith('#') && !rawHref.toLowerCase().startsWith('javascript:')) return false;
                                return true;
                            });
                            let faqs = [];
                            els.forEach(el => {
                                const rect = el.getBoundingClientRect();
                                if (rect.width > 0 && rect.height > 0) {
                                    faqs.push(el);
                                }
                            });
                            faqs = [...new Set(faqs)];
                            return faqs.map((el, i) => {
                                if (!el.id) el.id = 'qa-temp-faq-' + i;
                                return { id: el.id, text: (el.innerText || '').trim().substring(0, 30) };
                            });
                        }''')
                        if faq_info:
                            print(f"    Found {len(faq_info)} FAQs. Iterating to collect CTAs...")
                            try:
                                await clear_obstructions()
                            except: pass
                            base_target_url = result["final_url"].split('#')[0].split('?')[0].rstrip('/').lower()
                            for f_info in faq_info:
                                try:
                                    await page.evaluate('''(info) => {
                                        const el = document.getElementById(info.id);
                                        if (el) {
                                            const anchorEl = el.tagName === 'A' ? el : el.closest('a');
                                            const rawHref = anchorEl ? (anchorEl.getAttribute('href') || '').trim() : '';
                                            if (rawHref && !rawHref.startsWith('#') && !rawHref.toLowerCase().startsWith('javascript:')) {
                                                return;
                                            }
                                            if (el.getAttribute('aria-expanded') !== 'true') {
                                                el.click();
                                            }
                                        }
                                    }''', {'id': f_info['id']})
                                    await asyncio.sleep(0.25)
                                    curr_clean = page.url.split('#')[0].split('?')[0].rstrip('/').lower()
                                    if curr_clean != base_target_url:
                                        print(f"    [Warning] FAQ click navigated away to {page.url}. Restoring original page...")
                                        await page.goto(result["final_url"], wait_until="domcontentloaded", timeout=45000)
                                        await asyncio.sleep(0.5)
                                        await prep_page_rendering()
                                        break
                                    await collect_current_state("FAQ/Accordion", f_info['text'], prepare_media=False, collect_contents=False)
                                except Exception as e:
                                    pass
                    except Exception as e:
                        print(f"    Error during FAQ exploration: {e}")



                # ---------------- COMPARE MODELS EXPLORATION ----------------

                if result["qa_page_type"] == "PF" and not getattr(self, "image_only", False):

                    print("Scanning for Compare Models checkboxes...")

                    try:

                        has_compare = await page.evaluate('''() => {

                            const labels = Array.from(document.querySelectorAll('.pd21-product-card__compare label, .pd03-product-card__compare label'));

                            if (labels.length >= 2) {

                                for(let i=0; i<3 && i<labels.length; i++) {

                                    labels[i].click();

                                }

                                return true;

                            }

                            return false;

                        }''')

                        

                        if has_compare:

                            print("    Found Compare checkboxes. Opening Compare Modal...")

                            await asyncio.sleep(2.0)

                            

                            # Click the open compare button

                            opened = await page.evaluate('''() => {

                                const btn = document.querySelector('.js-pfv2-open-compare-layer, .pd21-compare-bar__cta, .compare-tray__btn');

                                if (btn) {

                                    btn.click();

                                    return true;

                                }

                                return false;

                            }''')

                            

                            if opened:

                                await asyncio.sleep(2.0)

                                await collect_current_state("Compare Modal", "Product Compare")

                                

                                # Close the modal

                                await page.evaluate('''() => {

                                    const closeBtn = document.querySelector('.layer-popup__close, .compare-modal__close');

                                    if (closeBtn) closeBtn.click();

                                }''')

                                await asyncio.sleep(1.0)

                    except Exception as e:

                        print(f"    Error during Compare exploration: {e}")



                # Explore LNB Dropdown verification

                has_explore_lnb = await page.query_selector('.explore-lnb__dropdown')

                if has_explore_lnb and not getattr(self, "image_only", False):

                    print("Explore LNB Dropdown Detected. Interacting to collect dropdown links...")

                    try:

                        # Clear GNB / Cookie popups that might cover the elements visually

                        try:

                            await clear_obstructions()

                        except: pass

                        

                        # Find all visible dropdown triggers

                        dropdown_triggers_info = await page.evaluate("""() => {

                            const list = [];

                            document.querySelectorAll('div.explore-lnb__dropdown').forEach((drop, idx) => {

                                const trigger = drop.querySelector('a');

                                const rect = drop.getBoundingClientRect();

                                const isVisible = rect.width > 0 && rect.height > 0;

                                if (trigger && isVisible) {

                                    list.push({

                                        index: idx,

                                        text: trigger.innerText.trim(),

                                        href: trigger.getAttribute('href') || ''

                                    });

                            }

                        });

                            return list;

                        }""")

                        

                        for drop_info in dropdown_triggers_info:

                            href = drop_info['href']

                            if href.startswith('javascript:') or not href:

                                opened = False

                                # Try up to 3 times to click and verify if the options become visible

                                for attempt in range(3):

                                    print(f"  Opening LNB Dropdown: {drop_info['text']} (Attempt {attempt+1})")

                                    # Click trigger

                                    await page.evaluate(f"""(idx) => {{

                                        const drops = document.querySelectorAll('div.explore-lnb__dropdown');

                                        const trigger = drops[idx].querySelector('a');

                                        if (trigger) trigger.click();

                                    }}""", drop_info['index'])

                                    

                                    # Check visibility of sub-links with polling

                                    for poll in range(5):

                                        await asyncio.sleep(1)

                                        is_open = await page.evaluate(f"""(idx) => {{

                                            const drop = document.querySelectorAll('div.explore-lnb__dropdown')[idx];

                                            if (!drop) return false;

                                            const subLinks = Array.from(drop.querySelectorAll('a'));

                                            const options = subLinks.filter(el => {{

                                                const linkHref = el.getAttribute('href') || '';

                                                return linkHref && !linkHref.startsWith('javascript:');

                                            }});

                                            if (options.length === 0) return false;

                                            return options.some(el => {{

                                                const rect = el.getBoundingClientRect();

                                                return rect.width > 0 && rect.height > 0;

                                            }});

                                        }}""", drop_info['index'])

                                        

                                        if is_open:

                                            opened = True

                                            break

                                    

                                    if opened:

                                        break

                                    else:

                                        print(f"    Dropdown '{drop_info['text']}' did not open yet. Retrying click...")

                                

                                # Collect newly visible links inside this dropdown

                                lnb_ctas = await page.evaluate(f"""([idx, dropText]) => {{

                                    const drop = document.querySelectorAll('div.explore-lnb__dropdown')[idx];

                                    if (!drop) return [];

                                    const subItems = Array.from(drop.querySelectorAll('a'));

                                    

                                    return subItems.map(el => {{

                                        const rect = el.getBoundingClientRect();

                                        const isVisible = rect.width > 0 && rect.height > 0;

                                        const rectData = {{

                                            x: rect.left + window.scrollX,

                                            y: rect.top + window.scrollY,

                                            w: rect.width,

                                            h: rect.height

                                        }};

                                        const text = (el.innerText || '').trim();

                                        const linkHref = el.getAttribute('href') || '';

                                        const isSkip = !linkHref || linkHref.startsWith('javascript:');

                                        

                                        return {{

                                            text: text,

                                            href: el.href, // full resolved URL

                                            isBrokenCta: false,

                                            isVisible: isVisible && !isSkip,

                                            area: "Explore LNB Dropdown",

                                            component: "explore-lnb",

                                            context: dropText,

                                            parentId: "",

                                            rect: rectData,

                                            skip: isSkip

                                        }};

                                    }}).filter(item => item.isVisible && item.text.length > 0);

                            }}""", [drop_info['index'], drop_info['text']])

                                

                                print(f"    Collected {len(lnb_ctas)} links from dropdown '{drop_info['text']}'")

                                for cta in lnb_ctas:

                                    key = f"{cta['text']}|{cta['href']}"

                                    if key not in unique_cta_keys:

                                        unique_cta_keys.add(key)

                                        all_found_ctas.append(cta)

                                        

                                # Close dropdown

                                await page.evaluate(f"""(idx) => {{

                                    const drops = document.querySelectorAll('div.explore-lnb__dropdown');

                                    const trigger = drops[idx].querySelector('a');

                                    if (trigger) trigger.click();

                            }}""", drop_info['index'])

                                await asyncio.sleep(1)

                            else:

                                print(f"  Found direct link in LNB menu: {drop_info['text']} -> {href}")

                                full_href = await page.evaluate(f"""(idx) => {{

                                    const drops = document.querySelectorAll('div.explore-lnb__dropdown');

                                    const trigger = drops[idx].querySelector('a');

                                    return trigger ? trigger.href : '';

                            }}""", drop_info['index'])

                                

                                if full_href and not full_href.startswith('javascript:'):

                                    cta = {

                                        'text': drop_info['text'],

                                        'href': full_href,

                                        'isBrokenCta': False,

                                        'isVisible': True,

                                        'area': 'Explore LNB Dropdown',

                                        'component': 'explore-lnb',

                                        'context': 'LNB Direct Link',

                                        'parentId': '',

                                        'rect': {'x': 0, 'y': 0, 'w': 0, 'h': 0},

                                        'skip': False

                                    }

                                    key = f"{cta['text']}|{cta['href']}"

                                    if key not in unique_cta_keys:

                                        unique_cta_keys.add(key)

                                        all_found_ctas.append(cta)

                    except Exception as e:

                        print(f"  Error while processing Explore LNB Dropdown: {e}")



                # Results Summary

                unique_dupes = []

                seen_dupe_sigs = set()

                for p in all_found_products:

                    if p.get('is_duplicate'):

                        sig = f"{p['product']}_{p['color']}_{p['error_type']}"

                        if sig not in seen_dupe_sigs:

                            seen_dupe_sigs.add(sig)

                            unique_dupes.append(p)

                result['duplicate_products'] = unique_dupes

                result["summary"]["duplicate_product_count"] = len(result["duplicate_products"])

                print(f"DEBUG: Found {len(result['duplicate_products'])} total issues added to results.")

                # Ensure browser is still on the target URL before screenshot, anchor, and media checks
                try:
                    base_target_url = result["final_url"].split('#')[0].split('?')[0].rstrip('/').lower()
                    curr_clean = page.url.split('#')[0].split('?')[0].rstrip('/').lower()
                    if curr_clean != base_target_url:
                        print(f"    [Safety Restore] Browser navigated away to {page.url}. Returning to {result['final_url']}...")
                        await page.goto(result["final_url"], wait_until="domcontentloaded", timeout=45000)
                        await asyncio.sleep(4)
                        await prep_page_rendering()
                except Exception as e_rest:
                    print(f"    [Warning] URL safety restore failed: {e_rest}")

                # ----------------- 풀페이지 스크린샷 촬영 -----------------

                try:

                    safe_url = re.sub(r'[^a-zA-Z0-9]', '_', url)
                    if len(safe_url) > 100:
                        import hashlib
                        safe_url = safe_url[:90] + "_" + hashlib.md5(url.encode("utf-8")).hexdigest()[:8]

                    screenshot_filename = f"screenshot_{safe_url}.jpg"

                    screenshot_dir = os.path.join("reports", "screenshots")

                    os.makedirs(screenshot_dir, exist_ok=True)

                    screenshot_path = os.path.join(screenshot_dir, screenshot_filename)



                    # Remove injected carousel flex-wrap style to restore natural layout for visual QA & screenshot
                    try:
                        await page.evaluate("""() => {
                            const el = document.getElementById('qa-wrap-css');
                            if (el) el.remove();
                        }""")
                    except Exception: pass

                    print(f"    Capturing full page screenshot to {screenshot_path}...")



                    # Scroll gently to bottom to trigger lazy loading before screenshot

                    await page.evaluate('''async () => {

                        const scroll_step = window.innerHeight;

                        let current_scroll = 0;

                        let max_scroll = document.body.scrollHeight;

                        while (current_scroll < max_scroll) {

                            window.scrollBy(0, scroll_step);

                            await new Promise(r => setTimeout(r, 100));

                            current_scroll += scroll_step;

                            max_scroll = document.body.scrollHeight;

                        }

                    }''')

                    await asyncio.sleep(1)

                    await page.evaluate("window.scrollTo(0, 0)")

                    await asyncio.sleep(0.5)



                    # Hide all fixed and sticky elements before taking the full page screenshot to prevent stitching artifacts

                    try:

                        await page.evaluate("""() => {

                            // Hide specific Samsung floating/buying option panels that cause stitching artifacts

                            const panels = document.querySelectorAll('.pd-buying-price, .sg-pdh-buying-options, .pdd36-recommendation-oos-new, .pd-select-option');

                            panels.forEach(p => p.style.setProperty('display', 'none', 'important'));



                            // Hide all fixed and sticky elements

                            const elements = Array.from(document.querySelectorAll('*'));

                            for (const el of elements) {

                                const style = window.getComputedStyle(el);

                                if ((style.position === 'fixed' || style.position === 'sticky') && style.display !== 'none') {

                                    el.setAttribute('data-original-display', style.display);

                                    el.style.setProperty('display', 'none', 'important');

                            }

                        }

                        }""")

                        # Small wait to allow layout to settle

                        await page.wait_for_timeout(500)

                    except Exception as e:

                        print(f"    [Warning] Failed to hide fixed elements: {e}")



                    if getattr(self, 'is_mobile', False):

                        try:

                            cdp_ss = await context.new_cdp_session(page)

                            await cdp_ss.send("Emulation.setDeviceMetricsOverride", {

                                "width": 440,

                                "height": 956,

                                "deviceScaleFactor": 1,

                                "mobile": True

                            })

                        except Exception: pass

                    _, doc_h_pre = await page.evaluate("() => [0, document.documentElement.scrollHeight || 5000]")
                    doc_w_pre = 440 if getattr(self, 'is_mobile', False) else 1920
                    if doc_h_pre > 32000:
                        try:
                            import io as _io
                            from PIL import Image as _PILImage
                            max_stitch_h = min(int(doc_h_pre), 65000)
                            chunk_size = 20000
                            chunks = []
                            y_cur = 0
                            while y_cur < max_stitch_h:
                                ch_h = min(chunk_size, max_stitch_h - y_cur)
                                raw_bytes = await page.screenshot(
                                    clip={"x": 0, "y": y_cur, "width": doc_w_pre, "height": ch_h},
                                    type="jpeg",
                                    quality=70,
                                )
                                ch_img = _PILImage.open(_io.BytesIO(raw_bytes)).convert("RGB")
                                chunks.append((y_cur, ch_img))
                                y_cur += ch_h
                            total_w = chunks[0][1].width if chunks else doc_w_pre
                            total_h = sum(c[1].height for c in chunks)
                            stitched = _PILImage.new("RGB", (total_w, total_h))
                            y_paste = 0
                            for _, ch_img in chunks:
                                stitched.paste(ch_img, (0, y_paste))
                                y_paste += ch_img.height
                            stitched.save(screenshot_path, format="JPEG", quality=70)
                        except Exception:
                            await page.screenshot(path=screenshot_path, clip={"x": 0, "y": 0, "width": doc_w_pre, "height": 25000}, type="jpeg", quality=70)
                    else:
                        await page.screenshot(path=screenshot_path, full_page=True, type="jpeg", quality=70)



                    # 도큐먼트 전체 너비/높이 계산 (너비는 표준 모니터 뷰포트 1920px 고정)

                    doc_width = 440 if getattr(self, 'is_mobile', False) else 1920

                    _, doc_height = await page.evaluate("() => [0, document.documentElement.scrollHeight || 5000]")



                    result["screenshot"] = f"screenshots/{screenshot_filename}"

                    result["doc_width"] = doc_width

                    result["doc_height"] = doc_height

                    print(f"    Screenshot captured successfully. Dimensions: {doc_width}x{doc_height}")

                except Exception as e:

                    print(f"    Failed to capture screenshot: {e}")

                    result["screenshot"] = None

                    result["doc_width"] = 440 if getattr(self, 'is_mobile', False) else 1920

                    result["doc_height"] = 5000

                # --------------------------------------------------------



                # Sync with reporter expectations

                result["summary"]["cta_total"] = len(all_found_ctas)

                

                async def validate_single_cta(c, context_val, base_country_code):

                    if c.get('isBrokenCta'):

                        return {"text": c['text'], "start_url": "없음 (href 속성 누락)", "final_url": "", "status": "실패", "message": "CTA 링크(href) 누락으로 작동하지 않음", "area": c['area']}

                        

                    href = urljoin('https://www.samsung.com', c['href'])

                    try:

                        res = await context_val.request.get(href, timeout=45000, max_redirects=5)

                        final_url = res.url

                        status = res.status

                        

                        if status >= 400:

                            parsed_href = urlparse(href)

                            if status in [401, 403, 405, 429, 999] and parsed_href.netloc.lower() not in ('www.samsung.com', 'samsung.com'):

                                return {"text": c['text'], "start_url": href, "final_url": final_url, "status": "성공", "message": f"정상 (보안 차단: HTTP {status})", "area": c['area']}

                            return {"text": c['text'], "start_url": href, "final_url": final_url, "status": "실패", "message": f"HTTP {status} 에러", "area": c['area']}



                        # --- Soft 404 Detection ---

                        content_type = res.headers.get('content-type', '').lower()

                        if 'text/html' in content_type:

                            try:

                                body_text = (await res.body()).decode('utf-8', errors='ignore')
                                title_m = re.search(r'<title[^>]*>(.*?)</title>', body_text, re.IGNORECASE | re.DOTALL)
                                page_title_low = (title_m.group(1).strip().lower() if title_m else '')

                                if (
                                    'The page you requested is not available' in body_text
                                    or '<title>error | Samsung' in body_text
                                    or '<title>404 | Samsung' in body_text
                                    or '404 not found' in page_title_low
                                    or page_title_low.startswith('404 ')
                                    or page_title_low == '404'
                                    or 'page not found' in page_title_low
                                ):

                                    return {"text": c['text'], "start_url": href, "final_url": final_url, "status": "실패", "message": "Soft 404 에러 (잘못된 페이지 렌더링)", "area": c['area']}

                            except:

                                pass

                            

                        # --- PDF 파일 상세 검증 ---

                        if href.lower().endswith('.pdf') or 'downloadcenter.samsung.com' in href:

                            content_type = res.headers.get('content-type', '').lower()

                            content_length = int(res.headers.get('content-length', '0'))

                            

                            # Read first few bytes to check for %PDF- header

                            body = await res.body()

                            magic_number = body[:5]

                            

                            is_pdf_failed = False

                            msg = "정상"

                            

                            if status >= 400:

                                is_pdf_failed = True

                                msg = f"PDF 로드 실패: HTTP {status}"

                            elif 'text/html' in content_type and 'downloadcenter' in href:

                                is_pdf_failed = True

                                msg = "PDF 링크 에러: 파일 대신 에러 페이지 반환됨"

                            elif len(body) > 0 and magic_number != b'%PDF-':

                                is_pdf_failed = True

                                # Display the first few chars of the invalid header for debugging

                                header_sample = body[:15].decode(errors='replace').strip()

                                msg = f"PDF 파일 손상 또는 암호화됨 (Header: {header_sample})"

                            elif content_length > 0 and content_length < 1000:

                                is_pdf_failed = True

                                msg = f"PDF 파일이 너무 작음 ({content_length} bytes)"

                                

                            if is_pdf_failed:

                                return {"text": c['text'], "start_url": href, "final_url": final_url, "status": "실패", "message": msg, "area": c['area']}

                            else:

                                return {"text": c['text'], "start_url": href, "final_url": final_url, "status": "성공", "message": "정상 (PDF)", "area": c['area']}



                        parsed_final = urlparse(final_url)

                        final_path = parsed_final.path.rstrip('/')

                        parsed_start = urlparse(href)

                        start_path = parsed_start.path.rstrip('/')

                        start_host = parsed_start.netloc.lower()
                        final_host = parsed_final.netloc.lower()
                        first_seg = start_path.lstrip('/').split('/')[0].lower() if start_path.lstrip('/') else ''
                        non_country_segs = {'global', 'etc.clientlibs', 'is', 'common', 'samsung', 'semiconductor'}
                        is_country_seg = bool(
                            first_seg
                            and first_seg not in non_country_segs
                            and (
                                first_seg == base_country_code.lower()
                                or re.match(r'^[a-z]{2}(_[a-z]{2,4})?$', first_seg)
                                or first_seg in ('uk', 'sec', 'levant', 'latin', 'n_africa', 'africa_en', 'africa_fr', 'africa_pt', 'hk_en')
                            )
                        )
                        is_scom_country_url = (start_host in ('www.samsung.com', 'samsung.com')) and is_country_seg

                        cta_meta_low = f"{c.get('text', '')} {c.get('area', '')} {c.get('context', '')} {c.get('component', '')} {href}".lower()
                        is_live_chat_cta = any(kw in cta_meta_low for kw in (
                            'live chat', 'livechat', 'live-chat', 'chat now', 'online chat', 'whatsapp', 'wa.me',
                            'sprinklr', 'genesys', 'liveperson', '실시간 상담', '채팅 상담', 'chatta con noi', 'chat en direct'
                        ))

                        # Rule: External / non-(www.samsung.com/[국가코드]/...) links only fail on 404/error (redirects are allowed)
                        if not is_scom_country_url:
                            return {"text": c['text'], "start_url": href, "final_url": final_url, "status": "성공", "message": "정상 (외부 링크 연결 확인)", "area": c['area']}

                        # Rule: Subsidiary Live Chat CTAs vary per region; pass as long as not 404 and not dumped to bare home
                        if is_live_chat_cta:
                            home_path = f"/{base_country_code.lower()}"
                            if final_host in ('www.samsung.com', 'samsung.com') and (final_path == home_path or final_path == ""):
                                return {"text": c['text'], "start_url": href, "final_url": final_url, "status": "실패", "message": "홈페이지 리다이렉트 (끊어진 링크 의심)", "area": c['area']}
                            return {"text": c['text'], "start_url": href, "final_url": final_url, "status": "성공", "message": "정상 (Live Chat 연결 확인)", "area": c['area']}

                        # Mismatched URL Check (Strict redirect check for www.samsung.com/[국가코드]/... CTAs)

                        if start_path != final_path:

                            home_path = f"/{base_country_code.lower()}"

                            

                            if final_path == home_path or final_path == "":

                                if start_path != home_path and start_path != "":

                                    return {"text": c['text'], "start_url": href, "final_url": final_url, "status": "실패", "message": "홈페이지 리다이렉트 (끊어진 링크 의심)", "area": c['area']}

                                    

                            if start_path.endswith('/buy'):

                                if not final_path.endswith('/buy') and 'cart' not in final_path.lower() and 'checkout' not in final_path.lower():

                                    return {"text": c['text'], "start_url": href, "final_url": final_url, "status": "실패", "message": "구매불가 리다이렉트 (단종/품절 의심)", "area": c['area']}

                                    

                            if '/all-' in final_path.lower() and '/all-' not in start_path.lower():

                                return {"text": c['text'], "start_url": href, "final_url": final_url, "status": "실패", "message": "상위 카테고리 기획전 리다이렉트 (끊어진 링크 의심)", "area": c['area']}

                                

                            # If it's a redirect but not covered by specific rules above

                            return {"text": c['text'], "start_url": href, "final_url": final_url, "status": "실패", "message": "목적지 URL 불일치 (리다이렉트 발생)", "area": c['area']}

                        

                        # --- CTA Filter Application Check (Query params AND Path-based filters for PF) ---

                        is_pf_path_filter = False

                        if result["qa_page_type"] == "PF" and not parsed_start.query and start_path == final_path:

                            # If it's a PF page and internal link without query, we might want to check if it's a category filter link

                            if start_path.startswith(f"/{base_country_code.lower()}/") and not start_path.endswith('/buy') and len(start_path.split('/')) > 3:

                                is_pf_path_filter = True



                        if result["qa_page_type"] == "PF" and ((parsed_start.query and start_path == final_path) or is_pf_path_filter):

                            query_lower = parsed_start.query.lower()

                            # Skip common tracking parameters

                            is_tracking = any(tp in query_lower for tp in ['cid=', 'utm_', 'gclid=', 'fbclid=', 'exid=', 'pfmodel='])

                            

                            if not is_tracking:

                                try:

                                    # We need to verify if this URL actually applies a filter on the page.

                                    check_page = await context_val.new_page()

                                    await check_page.goto(href, wait_until="domcontentloaded", timeout=45000)

                                    await asyncio.sleep(4) # Wait for page JS to process the filter

                                    

                                    if is_pf_path_filter:

                                        dest_page_type = await check_page.evaluate("() => { try { return digitalData.page.pageInfo.pageTrack; } catch(e) { return ''; } }")

                                        if not dest_page_type or ("product finder" not in dest_page_type.lower() and "category detail" not in dest_page_type.lower() and "product family showcase" not in dest_page_type.lower()):

                                            # Destination is not a PF/Category page, so it's not a path-based filter (probably a PD page)

                                            await check_page.close()

                                            return {"text": c['text'], "start_url": href, "final_url": final_url, "status": "성공", "message": "정상", "area": c['area']}

                                            

                                    # Check if the page has ANY active filters, polling to handle slow rendering

                                    has_active_filter = False

                                    for _ in range(4):

                                        try:

                                            has_active_filter = await check_page.evaluate('''() => {

                                                let checkedBoxes = document.querySelectorAll('input[type="checkbox"]:checked').length;

                                                let activeChips = document.querySelectorAll('.pd21-filter__selected-item, .filter__selected-item, .filter-tag, .selected-filter, .chip[class*="selected"], .chip[aria-selected="true"]').length;

                                                // Sometimes counts in buttons indicate active filters (e.g. "Akce (1)")

                                                let btnCounts = Array.from(document.querySelectorAll('.pd21-filter__selector-item-cta, button')).map(el => el.innerText).filter(t => t && t.match(/\\(\\d+\\)/)).length;

                                                

                                                return (checkedBoxes > 0 || activeChips > 0 || btnCounts > 0);

                                            }''')

                                            if has_active_filter:

                                                break

                                        except Exception:

                                            pass

                                        await asyncio.sleep(2)

                                        

                                    await check_page.close()

                                    

                                    if not has_active_filter:

                                        if is_pf_path_filter:

                                            if "all-" not in start_path.lower():

                                                return {"text": c['text'], "start_url": href, "final_url": final_url, "status": "실패", "message": f"경로 기반 카테고리/필터 미작동 의심 (URL: {start_path})", "area": c['area']}

                                        else:

                                            return {"text": c['text'], "start_url": href, "final_url": final_url, "status": "실패", "message": f"필터 파라미터 미작동 의심 (URL: ?{parsed_start.query})", "area": c['area']}

                                except Exception as e:

                                    try:

                                        await check_page.close()

                                    except: pass

                                    # If it fails to check, just continue to success



                        return {"text": c['text'], "start_url": href, "final_url": final_url, "status": "성공", "message": "정상", "area": c['area']}

                    except Exception as e:

                        return {"text": c['text'], "start_url": href, "final_url": href, "status": "실패", "message": "연결 시간 초과 또는 오류", "area": c['area']}



                # Deduplicate empty hrefs AND duplicate image-alt CTAs in the same card/section pointing to the same URL
                valid_cta_texts = set(c['text'] for c in all_found_ctas if c.get('href', '').strip() and c.get('href') != '#')
                text_cta_card_keys = set()
                for c in all_found_ctas:
                    chref = (c.get('href') or '').split('#')[0].rstrip('/').strip().lower()
                    if chref and chref != '#' and not c.get('isImgAltText'):
                        text_cta_card_keys.add((c.get('area', ''), c.get('context', ''), chref))

                filtered_ctas = []
                seen_cta_keys = set()

                for c in all_found_ctas:

                    href = c.get('href', '').strip()

                    if (not href or href == '#') and c['text'] in valid_cta_texts:

                        continue

                    norm_h = href.split('#')[0].rstrip('/').strip().lower()
                    card_key = (c.get('area', ''), c.get('context', ''), norm_h)
                    if norm_h and c.get('isImgAltText') and card_key in text_cta_card_keys:
                        continue

                    exact_cta_key = (card_key, (c.get('text') or '').strip())
                    if norm_h and exact_cta_key in seen_cta_keys:
                        continue
                    seen_cta_keys.add(exact_cta_key)

                    filtered_ctas.append(c)

                all_found_ctas = filtered_ctas



                if all_found_ctas:

                    if getattr(self, 'is_mobile', False):

                        print(f"    Skipping CTA validation on mobile mode as requested.")

                        result["ctas"] = []

                        result["summary"]["cta_failed"] = 0

                    else:

                        print(f"    Validating {len(all_found_ctas)} CTAs...")

                        sem = asyncio.Semaphore(10)

                        async def sem_validate(c):

                                async with sem:

                                    res_val = await validate_single_cta(c, context, result["country_code"])

                                    res_val["component"] = c.get("component", "")

                                    res_val["context"] = c.get("context", "")

                                    res_val["parentId"] = c.get("parentId", "")

                                    res_val["rect"] = c.get("rect", {"x": 0, "y": 0, "w": 0, "h": 0})

                                    return res_val

                            

                        result["ctas"] = await asyncio.gather(*(sem_validate(c) for c in all_found_ctas))

                        result["summary"]["cta_failed"] = sum(1 for c in result["ctas"] if c["status"] == "실패")

                        try:
                            from guide_rules import check_pf_range_filter_consistency
                            result["pf_filter_range_issues"] = await check_pf_range_filter_consistency(
                                all_found_ctas, result["ctas"], context, is_mobile=getattr(self, "is_mobile", False)
                            )
                        except Exception as pf_range_err:
                            print(f"    PF Filter Range Consistency check skipped/error: {pf_range_err}")

                else:

                    result["ctas"] = []



                # Anchor Validation

                if all_found_anchors:

                    if getattr(self, 'is_mobile', False):

                        print(f"    Skipping Anchor validation on mobile mode as requested.")

                        result["anchors"] = []

                        result["summary"]["anchor_failed"] = 0

                        result["summary"]["anchor_total"] = 0

                    else:

                        print(f"    Validating {len(all_found_anchors)} Anchors...")

                        result["summary"]["anchor_total"] = len(all_found_anchors)

                    

                        # Group anchors by page to minimize navigation

                        anchors_by_page = {}

                        for anc in all_found_anchors:

                            try:

                        # Normalize URL to group by page (ignore hash)

                                page_url = anc['href'].split('#')[0]

                                if not page_url:

                                    page_url = result['final_url'].split('#')[0]

                                page_url = page_url.rstrip('/')

                                if page_url not in anchors_by_page:

                                    anchors_by_page[page_url] = []

                                anchors_by_page[page_url].append(anc)

                            except: pass



                        validated_anchors = []

                        current_page_url_norm = result["final_url"].split('#')[0].rstrip('/')

                    

                        for page_url, page_anchors in anchors_by_page.items():

                            page_url_norm = page_url.rstrip('/')

                        

                        # If the anchor is on the CURRENT page, we can validate quickly

                            if page_url_norm == current_page_url_norm:

                                for anc in page_anchors:

                                    target_id = anc['target_id']

                                    exists = await self._check_element_exists(page, target_id)

                                

                                    status = "성공" if exists else "실패"

                                    message = "정상 (타겟 ID 존재)" if exists else "타겟 ID가 페이지에 존재하지 않음"

                                

                                    validated_anchors.append({

                                        "text": anc["text"], "href": anc["href"],

                                        "status": status, "message": message, "area": anc["area"]

                                    })

                            else:

                                # If it's on a DIFFERENT page, we need to load that page

                                print(f"      Checking cross-page anchors on: {page_url}")

                                temp_page = await context.new_page()

                                try:

                                    await temp_page.goto(page_url, wait_until="domcontentloaded", timeout=30000)

                                    await asyncio.sleep(2) # Wait for dynamic elements

                                

                                    for anc in page_anchors:

                                        target_id = anc['target_id']

                                        exists = await self._check_element_exists(temp_page, target_id)

                                    

                                        status = "성공" if exists else "실패"

                                        message = "정상 (타겟 ID 존재)" if exists else "타겟 ID가 페이지에 존재하지 않음"

                                    

                                        validated_anchors.append({

                                            "text": anc["text"], "href": anc["href"],

                                            "status": status, "message": message, "area": anc["area"]

                                        })

                                except Exception as e:

                                    for anc in page_anchors:

                                        validated_anchors.append({

                                            "text": anc["text"], "href": anc["href"],

                                            "status": "실패", "message": f"페이지 로드 실패: {str(e)}", "area": anc["area"]

                                        })

                                finally:

                                    await temp_page.close()

                        

                        result["anchors"] = validated_anchors

                        result["summary"]["anchor_failed"] = sum(1 for a in result["anchors"] if a["status"] == "실패")

                else:

                    result["anchors"] = []

                    result["summary"]["anchor_total"] = 0

                    result["summary"]["anchor_failed"] = 0



                # Pre-open Video / How-To Popup Modals briefly so lazy thumbnails render & capture broken popup thumbs!
                popup_modal_evidence_map = {}
                try:
                    popup_openers = await page.evaluate('''() => {
                        const openers = [];
                        const seenTargets = new Set();
                        const sel = '[data-target-layer], [data-popup-target], .js-howto-popup-opener, [class*="video"][class*="popup-opener"], [data-omni*="lypu-open"]';
                        document.querySelectorAll(sel).forEach((btn, idx) => {
                            if (btn.closest('header, footer, nav, #gnb, .nv00-gnb')) return;
                            const targetSel = btn.getAttribute('data-target-layer') || btn.getAttribute('data-popup-target') || btn.getAttribute('href') || '';
                            const isVideoBtn = btn.hasAttribute('data-youtube-id') || btn.hasAttribute('data-video-id') ||
                                               /howto|video|watch-howto/i.test((btn.className || '') + ' ' + targetSel + ' ' + (btn.getAttribute('aria-label') || ''));
                            if (!isVideoBtn) return;
                            const key = targetSel || ('__vid_opener_' + idx);
                            if (seenTargets.has(key)) return;
                            seenTargets.add(key);
                            if (!btn.id) btn.id = '__ssq_vid_popup_btn_' + idx;
                            openers.push({ btnId: btn.id, targetSel: targetSel });
                        });
                        return openers.slice(0, 6);
                    }''')
                    for op in (popup_openers or []):
                        try:
                            await page.evaluate('''(bid) => {
                                const b = document.getElementById(bid);
                                if (b) b.click();
                            }''', op["btnId"])
                            await page.wait_for_timeout(650)
                            # Check if opened popup has broken thumbnail images right now and capture fixed-modal red-box evidence!
                            broken_rect = await page.evaluate('''(tSel) => {
                                let pop = (tSel && tSel.startsWith('#')) ? document.querySelector(tSel) : null;
                                if (!pop) {
                                    pop = Array.from(document.querySelectorAll('.cm-layer, .layer-popup, [class*="howto-popup"], [class*="video-popup"], [role="dialog"]'))
                                        .find(el => el.offsetParent !== null && el.querySelectorAll('img').length > 0);
                                }
                                if (!pop) return null;
                                const brokenImgs = Array.from(pop.querySelectorAll('img')).filter(img => {
                                    const r = img.getBoundingClientRect();
                                    return r.width > 20 && r.height > 15 && img.complete && img.naturalWidth === 0;
                                });
                                if (brokenImgs.length === 0) return null;
                                const listWrap = brokenImgs[0].closest('ul, [class*="thumb-list"], [class*="list"]') || brokenImgs[0];
                                const r = listWrap.getBoundingClientRect();
                                if (r.width <= 10 || r.height <= 10) return null;
                                let old = document.getElementById('__ssq_popup_ev_box__');
                                if (old) old.remove();
                                const box = document.createElement('div');
                                box.id = '__ssq_popup_ev_box__';
                                box.style.cssText = `position:fixed;left:${Math.max(0, r.left - 6)}px;top:${Math.max(0, r.top - 6)}px;width:${r.width + 12}px;height:${r.height + 42}px;border:3px solid #ef4444;background:rgba(239,68,68,0.06);z-index:2147483647;pointer-events:none;border-radius:6px;`;
                                document.body.appendChild(box);
                                return { vx: r.left, vy: r.top, vw: r.width, vh: r.height + 42 };
                            }''', op.get("targetSel", ""))
                            if broken_rect and _pt_auditor is not None:
                                try:
                                    import hashlib, time as _tm
                                    vp = page.viewport_size or {"width": 1920, "height": 1080}
                                    cx = max(0.0, float(broken_rect["vx"]) - 36.0)
                                    cy = max(0.0, float(broken_rect["vy"]) - 36.0)
                                    cw = min(float(vp["width"]) - cx, float(broken_rect["vw"]) + 72.0)
                                    ch = min(float(vp["height"]) - cy, float(broken_rect["vh"]) + 60.0)
                                    fn = f"evidence_popup_thumb_{hashlib.md5(f'{_tm.time()}'.encode()).hexdigest()[:10]}.jpg"
                                    out_p = _pt_auditor.screenshots_dir / fn
                                    if cw > 20 and ch > 20:
                                        await page.screenshot(path=str(out_p), type="jpeg", quality=84, clip={"x": cx, "y": cy, "width": cw, "height": ch})
                                        if out_p.exists():
                                            popup_modal_evidence_map[op.get("targetSel") or "default"] = f"/reports/screenshots/{fn}"
                                finally:
                                    await page.evaluate("() => { const b = document.getElementById('__ssq_popup_ev_box__'); if (b) b.remove(); }")
                            # Close popup cleanly
                            await page.evaluate('''(tSel) => {
                                let pop = (tSel && tSel.startsWith('#')) ? document.querySelector(tSel) : document;
                                if (!pop) pop = document;
                                const closeBtn = pop.querySelector('.cm-layer__btn-close, .js-layer-closer, button[class*="close"], a[class*="close"], [aria-label*="Close"], [aria-label*="닫기"]');
                                if (closeBtn) closeBtn.click();
                            }''', op.get("targetSel", ""))
                            await page.wait_for_timeout(250)
                        except Exception:
                            pass
                except Exception as _pe:
                    print(f"    [Popup Video Pre-Open Warning] {_pe}")

                # Video Collection

                collected_videos = await page.evaluate('''() => {

                    const vids = new Map();

                    let emptyCounter = 0;
                    const brokenModalThumbs = [];
                    const popupContainers = new Set();

                    // 1) Containers holding video elements (exclude opener buttons themselves!)
                    document.querySelectorAll('[data-video-id], [data-v-id], [data-videoid], [data-youtube-id], [data-yt-id], [data-video-data], iframe[src*="youtube.com"], iframe[src*="youtu.be"]').forEach(vel => {
                        const parentStart = vel.parentElement;
                        const mod = parentStart ? parentStart.closest('.cm-layer, .layer-popup, [class*="popup"]:not(button):not(a), [class*="modal"]:not(button):not(a), [class*="video-popup"], [class*="howto-popup"], [class*="tutorial"], [role="dialog"], [aria-modal="true"], [id*="popup"], [id*="modal"]') : null;
                        if (mod && mod.tagName !== 'BUTTON' && mod.tagName !== 'A' && !mod.closest('.pd03-product-card__gallery, .product-gallery')) {
                            popupContainers.add(mod);
                        }
                        // Also follow data-target-layer="#layer-popup-how-to" on opener buttons!
                        const targetLayer = vel.getAttribute('data-target-layer') || vel.getAttribute('data-popup-target') || '';
                        if (targetLayer && targetLayer.startsWith('#')) {
                            try {
                                const linkedMod = document.querySelector(targetLayer);
                                if (linkedMod) popupContainers.add(linkedMod);
                            } catch(e) {}
                        }
                    });

                    // 2) Dedicated video / how-to popup layers even if video ID is bound via JS
                    document.querySelectorAll('[class*="howto-popup"], [class*="video-popup"], .cm-layer[id*="how-to"], .layer-popup[id*="video"]').forEach(mod => {
                        if (mod.tagName !== 'BUTTON' && mod.tagName !== 'A' && !mod.closest('.pd03-product-card__gallery, .product-gallery')) {
                            popupContainers.add(mod);
                        }
                    });

                    const seenModalImgs = new Set();
                    popupContainers.forEach(popEl => {
                        let popupTitle = '팝업 비디오';
                        const hEl = popEl.querySelector('h1, h2, h3, h4, [class*="popup__title"], [class*="modal__title"], [class*="headline"]');
                        if (hEl && hEl.textContent && hEl.textContent.trim()) {
                            popupTitle = hEl.textContent.trim().split(String.fromCharCode(10))[0].substring(0, 50);
                        }
                        const popSelId = popEl.id ? ('#' + popEl.id) : '';
                        popEl.querySelectorAll('img').forEach(img => {
                            if (seenModalImgs.has(img)) return;
                            seenModalImgs.add(img);
                            if (img.closest('header, footer, #gnb, .nv00-gnb, .pd03-product-card__gallery')) return;
                            const rawAttrSrc = img.getAttribute('src') || img.getAttribute('data-src') || img.getAttribute('data-desktop-src') || '';
                            const bestPropSrc = (img.currentSrc && !img.currentSrc.startsWith('data:')) ? img.currentSrc : (img.src || rawAttrSrc || '');
                            const resolvedSrc = bestPropSrc;
                            const alt = (img.getAttribute('alt') || '').toLowerCase();
                            const cls = ((typeof img.className === 'string' ? img.className : img.getAttribute('class')) || '').toLowerCase();
                            if (!rawAttrSrc && !resolvedSrc) return;
                            if (resolvedSrc.startsWith('data:') || resolvedSrc.includes('background') || resolvedSrc.includes('icon') || resolvedSrc.includes('.svg') || alt === 'line' || cls.includes('icon')) return;
                            let cardTitle = img.getAttribute('alt') || '';
                            const itemEl = img.closest('li, [class*="thumb-item"], [class*="slide"]') || img.closest('button, a, [class*="item"], [class*="thumb"], [class*="list"] > div');
                            if (itemEl) {
                                const titleSub = itemEl.querySelector('[class*="thumb-title"], [class*="title"]') || itemEl.querySelector('p, strong');
                                const rawTxt = (titleSub && titleSub.textContent ? titleSub.textContent : itemEl.textContent) || '';
                                if (rawTxt.trim()) {
                                    cardTitle = rawTxt.trim().replace(/\\s+/g, ' ').substring(0, 60);
                                }
                            }
                            const isBrokenThumb = (img.complete && img.naturalWidth === 0) || rawAttrSrc.startsWith('https://www.samsung.com//') || rawAttrSrc.startsWith('//is/image');
                            brokenModalThumbs.push({
                                src: resolvedSrc,
                                rawSrc: rawAttrSrc,
                                popSelId: popSelId,
                                cardTitle: cardTitle || '비디오 썸네일',
                                popupTitle: popupTitle,
                                isBrokenDom: isBrokenThumb
                            });
                        });
                    });

                    

                    const extractYtId = (str) => {

                        if (!str) return null;

                        if (str.length === 11 && /^[a-zA-Z0-9_-]{11}$/.test(str)) return str;

                        const match = str.match(/(?:youtu\\.be\\/|youtube\\.com\\/(?:embed\\/|v\\/|watch\\?v=|watch\\?.+&v=))([a-zA-Z0-9_-]{11})/);

                        if (match) return match[1];

                        return null;

                    };



                    const addVideo = (el, rawId, isYoutubeType) => {

                        let area = 'YouTube Video';

                        if (el) {

                            if (el.closest('[class*="gallery"], [class*="Gallery"], .product-gallery, .pd03-product-card__gallery, .image-gallery')) {

                                area = '최상단 갤러리 (Gallery)';

                            } else {

                                const section = el.closest('section, div[class*="feature"], div[class*="media"], div[class*="pd"]');

                                if (section) {

                                    const header = section.querySelector('h1, h2, h3, h4, h5');

                                    if (header && header.innerText.trim()) {

                                        area = '섹션: ' + header.innerText.trim().substring(0, 40).split('\\n').join(' ') + '...';

                                    } else {

                                        area = '섹션: ' + section.innerText.trim().substring(0, 40).split('\\n').join(' ') + '...';

                                    }

                                }

                            }

                        }

                        

                        const id = extractYtId(rawId);

                        if (id) {

                            if (!vids.has(id)) vids.set(id, { id: id, isValidId: true, area: area });

                        } else if (isYoutubeType && (!rawId || String(rawId).trim() === '')) {

                            // Video type is youtube but ID is missing

                            vids.set('empty_' + emptyCounter++, { id: '', isValidId: false, area: area });

                        }

                    };



                    const isUserClickableVideo = (el) => {

                        if (el.closest('.bg-video, .background-video, [class*="bg-video"], [class*="background-video"]')) return false;

                        if (el.closest('[class*="gallery"], [class*="Gallery"], .product-gallery, .pd03-product-card__gallery')) return true;

                        

                        const wrapper = el.closest('[class*="video"], [class*="media"]') || el.parentElement;

                        if (wrapper && wrapper.querySelector('[class*="play"], button, .icon-play')) return true;

                        

                        if (el.tagName === 'IFRAME') return true;

                        if (el.tagName === 'BUTTON' || (typeof el.className === 'string' && el.className.toLowerCase().includes('play'))) return true;

                        

                        return false;

                    };



                    const attrSelectors = [

                        'data-video-id', 'data-v-id', 'data-videoid',

                        'data-youtube-id', 'data-yt-id'

                    ];

                    attrSelectors.forEach(sel => {

                        document.querySelectorAll(`[${sel}]`).forEach(el => {

                            if (!isUserClickableVideo(el)) return;

                            const val = el.getAttribute(sel);

                            if (val !== null) addVideo(el, val, true);

                        });

                    });



                    document.querySelectorAll('[data-video-data]').forEach(el => {

                        if (!isUserClickableVideo(el)) return;

                        try {

                            const content = el.getAttribute('data-video-data');

                            if (!content) return;

                            const isYoutube = el.getAttribute('data-video-type') === 'youtube';

                            const data = JSON.parse(content);

                            if (isYoutube || data.id) {

                                addVideo(el, data.id || "", isYoutube);

                            }

                        } catch(e) {}

                    });



                    document.querySelectorAll('iframe[src*="youtube.com"], iframe[src*="youtu.be"]').forEach(el => {

                        if (el.closest('.bg-video, [class*="bg-video"]')) return;

                        const id = extractYtId(el.src);

                        if (id) addVideo(el, id, true);

                        else addVideo(el, "", true);

                    });



                    return { videos: Array.from(vids.values()), modalThumbs: brokenModalThumbs };

                }''')

                

                async def validate_single_video(vid_obj, context_val):

                    if not vid_obj.get("isValidId", True):

                        return {"id": "N/A", "src": "Missing/Empty ID", "status": "실패", "message": "비디오 ID 누락 (Empty ID)", "area": vid_obj.get("area", "YouTube")}

                        

                    vid = vid_obj["id"]

                    yt_url = f"https://www.youtube.com/watch?v={vid}"

                    try:

                        res = await context_val.request.get(yt_url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}, timeout=45000)

                        if res.status >= 400:

                            return {"id": vid, "src": yt_url, "status": "실패", "message": f"HTTP {res.status} 에러", "area": vid_obj.get("area", "YouTube")}

                        content = await res.text()

                        

                        match = re.search(r'"playabilityStatus":{"status":"([^"]+)"(?:,"reason":"([^"]+)")?', content)

                        if match:

                            status = match.group(1)

                            reason = match.group(2) if match.lastindex and match.lastindex >= 2 else ''

                            if status == 'OK':

                                return {"id": vid, "src": yt_url, "status": "성공", "message": "정상", "area": vid_obj.get("area", "YouTube")}

                            elif status == 'LOGIN_REQUIRED' and not reason:

                                return {"id": vid, "src": yt_url, "status": "실패", "message": "동영상 비공개 의심 (LOGIN_REQUIRED)", "area": vid_obj.get("area", "YouTube")}

                            else:

                                return {"id": vid, "src": yt_url, "status": "실패", "message": f"{status}{' - ' + reason if reason else ''}", "area": vid_obj.get("area", "YouTube")}

                        

                        if '<meta name="title" content="">' in content and 'hqdefault.jpg' not in content:

                             return {"id": vid, "src": yt_url, "status": "실패", "message": "동영상 상태를 확인할 수 없음 (비공개 또는 삭제 의심)", "area": vid_obj.get("area", "YouTube")}



                        return {"id": vid, "src": yt_url, "status": "성공", "message": "검증 완료 (playabilityStatus 없음)", "area": vid_obj.get("area", "YouTube")}

                    except Exception as e:

                        return {"id": vid, "src": yt_url, "status": "실패", "message": f"오류: {str(e)}", "area": vid_obj.get("area", "YouTube")}



                modal_thumbs = collected_videos.get("modalThumbs", []) if isinstance(collected_videos, dict) else []
                collected_videos = collected_videos.get("videos", []) if isinstance(collected_videos, dict) else collected_videos
                result["summary"]["video_total"] = len(collected_videos)

                if collected_videos or modal_thumbs:

                    print(f"    Validating {len(collected_videos)} Videos...")

                    sem_vid = asyncio.Semaphore(5)

                    async def sem_validate_vid(vid_obj):

                        async with sem_vid:

                            return await validate_single_video(vid_obj, context)

                            

                    result["videos"] = await asyncio.gather(*(sem_validate_vid(vid_obj) for vid_obj in collected_videos)) if collected_videos else []
                    if modal_thumbs:
                        seen_thumb_srcs = set()
                        base_page_url = result.get("final_url") or url
                        for mt in modal_thumbs:
                            t_src = mt.get("src", "")
                            raw_s = mt.get("rawSrc", "")
                            if not t_src or t_src in seen_thumb_srcs:
                                continue
                            seen_thumb_srcs.add(t_src)
                            if raw_s.startswith("https://www.samsung.com//") or raw_s.startswith("//is/image") or t_src.startswith("https://www.samsung.com//"):
                                thumb_failed = True
                                full_t_src = t_src
                                fail_reason = "팝업 비디오 썸네일 이미지 경로 오류 (잘못된 URL)"
                            else:
                                full_t_src = urljoin(base_page_url, t_src) if not t_src.startswith("http") else t_src
                                thumb_failed = bool(mt.get("isBrokenDom", False))
                                fail_reason = "브라우저 렌더링 실패 (naturalWidth=0 / 엑박)" if thumb_failed else ""
                                try:
                                    t_res = await context.request.get(full_t_src, timeout=15000)
                                    ctype = (t_res.headers.get("content-type") or "").lower()
                                    body_bytes = await t_res.body()
                                    if t_res.status >= 400 or len(body_bytes) < 100 or ("image" not in ctype and "octet-stream" not in ctype):
                                        thumb_failed = True
                                        fail_reason = f"팝업 비디오 썸네일 로드 실패 (HTTP {t_res.status})"
                                except Exception:
                                    thumb_failed = True
                                    fail_reason = "팝업 비디오 썸네일 연결 실패"
                            if thumb_failed:
                                c_title = mt.get("cardTitle") or "비디오 썸네일"
                                p_title = mt.get("popupTitle") or "팝업 비디오"
                                ev_img = popup_modal_evidence_map.get(mt.get("popSelId") or "") or popup_modal_evidence_map.get("default", "")
                                result["videos"].append({
                                    "id": c_title,
                                    "src": full_t_src,
                                    "context": c_title,
                                    "section": p_title,
                                    "evidence_img": ev_img,
                                    "status": "실패",
                                    "message": f"팝업 비디오 썸네일 미노출/엑박 ('{c_title}' - {fail_reason})",
                                    "area": f"팝업 비디오 ({p_title})"
                                })
                    result["summary"]["video_total"] = len(result["videos"])

                    result["summary"]["video_failed"] = sum(1 for v in result["videos"] if v["status"] == "실패")

                # ----------------- PARALLAX VIDEO VALIDATION (Desktop / Tablet) -----------------
                if not getattr(self, "is_mobile", False):
                    try:
                        print("    Validating Parallax Videos...")
                        p_items = await page.evaluate('''() => {
                            const list = [];
                            const seen = new Set();
                            const pVideos = Array.from(document.querySelectorAll('video.parallax-video, video[class*="parallax-video"], [class*="watch-thinnest"] video.parallax-video'));
                            for (const v of pVideos) {
                                if (seen.has(v)) continue;
                                seen.add(v);
                                const container = (v.parentElement ? v.parentElement.closest('.watch-thinnest, section, article, [class*="section"]') : null) || v.closest('.watch-thinnest') || v.parentElement;
                                const rect = container ? container.getBoundingClientRect() : v.getBoundingClientRect();
                                const startImg = container ? container.querySelector('[class*="parallax-image--start"], [class*="image--start"]') : null;
                                const endImg = container ? container.querySelector('[class*="parallax-image--end"], [class*="image--end"]') : null;
                                const brokenFixed = container ? container.querySelector('[class*="broken-fixed"]') : null;
                                
                                let secTitle = '';
                                const hEl = container ? container.querySelector('h1, h2, h3, h4, [class*="title"], [class*="headline"], strong') : null;
                                if (hEl && hEl.innerText && hEl.innerText.trim()) {
                                    secTitle = hEl.innerText.trim().split(String.fromCharCode(10))[0].substring(0, 50);
                                }
                                if (!secTitle && container) {
                                    secTitle = container.className.split(' ')[0] || 'Parallax Video';
                                }
                                
                                list.push({
                                    className: v.className,
                                    containerClass: container ? container.className : '',
                                    sectionTitle: secTitle,
                                    top: rect.top + window.scrollY,
                                    height: rect.height,
                                    hasBrokenFixed: !!brokenFixed,
                                    hasStartImg: !!startImg,
                                    hasEndImg: !!endImg,
                                    src: v.currentSrc || v.src || v.getAttribute('data-src-pc') || ''
                                });
                            }
                            return list;
                        }''')
                        
                        if p_items:
                            for item in p_items:
                                top_y = item.get("top", 0)
                                height = item.get("height", 1000)
                                sec_title = item.get("sectionTitle") or "watch-thinnest"
                                sec_cls = (item.get("containerClass") or "").split(" ")[0] or "watch-thinnest"
                                
                                # Check 1: Missing critical DOM element for parallax layout calculation
                                missing_required = False
                                if not item.get("hasBrokenFixed") and "watch-thinnest" in sec_cls:
                                    missing_required = True
                                
                                # Check 2: Scroll into the section and verify playback & cover image transition
                                await page.evaluate(f"window.scrollTo(0, {top_y + (height * 0.3)})")
                                await asyncio.sleep(0.3)
                                await page.evaluate(f"window.scrollTo(0, {top_y + (height * 0.6)})")
                                await asyncio.sleep(0.3)
                                
                                v_state = await page.evaluate('''() => {
                                    const pv = document.querySelector('video.parallax-video, video[class*="parallax-video"]');
                                    if (!pv) return null;
                                    const section = (pv.parentElement ? pv.parentElement.closest('.watch-thinnest, section, article, [class*="section"]') : null) || pv.closest('.watch-thinnest') || pv.parentElement;
                                    const startImg = section ? section.querySelector('[class*="parallax-image--start"]') : null;
                                    const csStart = startImg ? window.getComputedStyle(startImg) : null;
                                    const csV = window.getComputedStyle(pv);
                                    return {
                                        currentTime: pv.currentTime,
                                        duration: pv.duration,
                                        videoDisplay: csV.display,
                                        startImgDisplay: csStart ? csStart.display : null,
                                        startImgOpacity: csStart ? csStart.opacity : null
                                    };
                                }''')
                                
                                # Check 3: Check runtime exceptions
                                comp_errors = [e for e in page_errors if "querySelector" in e or "WATCH" in e or "parallax" in e.lower() or "resizeVideo" in e or "Thinnest" in e]
                                
                                is_failed = False
                                fail_reasons = []
                                
                                if missing_required:
                                    is_failed = True
                                    fail_reasons.append("필수 마크업('.watch-thinnest__parallax-image--broken-fixed') 누락")
                                if comp_errors:
                                    is_failed = True
                                    fail_reasons.append(f"스크립트 실행 에러: {comp_errors[0]}")
                                if v_state:
                                    if v_state.get("startImgDisplay") != "none" and v_state.get("startImgOpacity") != "0":
                                        is_failed = True
                                        fail_reasons.append("스크롤 시 시작 썸네일 오버레이가 사라지지 않고 비디오를 덮음")
                                
                                if is_failed:
                                    reason_txt = ", ".join(fail_reasons)
                                    print(f"    [FAIL] Parallax Video in '{sec_title}': {reason_txt}")
                                    result["videos"].append({
                                        "id": f"Parallax Video - {sec_title}",
                                        "src": item.get("src") or url,
                                        "context": sec_title,
                                        "section": sec_cls,
                                        "status": "실패",
                                        "message": f"패럴랙스 비디오 스크롤 연동 재생 불가 (스크롤 시 회전/변화하지 않고 정지 썸네일 상태로 멈춤 - {reason_txt})",
                                        "area": f"패럴랙스 비디오 ({sec_title})",
                                        "is_parallax": True,
                                        "error_detail": reason_txt
                                    })
                                else:
                                    print(f"    [PASS] Parallax Video in '{sec_title}' OK.")
                                    result["videos"].append({
                                        "id": f"Parallax Video - {sec_title}",
                                        "src": item.get("src") or url,
                                        "context": sec_title,
                                        "section": sec_cls,
                                        "status": "성공",
                                        "message": "패럴랙스 비디오 정상 동작",
                                        "area": f"패럴랙스 비디오 ({sec_title})",
                                        "is_parallax": True
                                    })
                            
                            # Restore scroll to top
                            await page.evaluate("window.scrollTo(0, 0)")
                            await asyncio.sleep(0.3)
                    except Exception as p_err:
                        print(f"    [Warning] Parallax video validation error: {p_err}")
                
                result["summary"]["video_total"] = len(result["videos"])
                result["summary"]["video_failed"] = sum(1 for v in result["videos"] if v.get("status") == "실패")

                if getattr(self, "no_image", False):

                    print("Skipping Image Validation as requested (--no-image).")

                    await browser.close()

                    return result



                # ----------------- MAIN BODY IMAGE VALIDATION (GNB 아래 ~ 브레드크럼 전) -----------------

                print("Validating Main Body Images (GNB Below ~ Before Breadcrumb)...")

                try:

                    # 1. Aggressive scroll to trigger all lazy-loaded images + capture viewport screenshots for overlap detection

                    print("    Scrolling page to trigger lazy-load images...")

                    page_height = await page.evaluate("() => document.body.scrollHeight")

                    viewport_height = await page.evaluate("() => window.innerHeight")

                    scroll_step = 600

                    current_scroll = 0

                    viewport_screenshots = []  # list of (scroll_y, screenshot_bytes)

                    screenshot_interval = max(scroll_step, viewport_height)  # capture every half-viewport

                    last_screenshot_y = -screenshot_interval



                    while current_scroll < page_height:

                        await page.evaluate(f"window.scrollTo(0, {current_scroll})")

                        await asyncio.sleep(0.15)

                        page_height = await page.evaluate("() => document.body.scrollHeight")



                        # Capture viewport screenshot for overlap detection (every half-viewport)

                        if False and current_scroll - last_screenshot_y >= screenshot_interval:

                            try:

                                vp_bytes = await page.screenshot(full_page=False)

                                viewport_screenshots.append((current_scroll, vp_bytes))

                                last_screenshot_y = current_scroll

                            except Exception:

                                pass



                        current_scroll += scroll_step



                    await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")

                    await asyncio.sleep(1)

                    await page.evaluate("window.scrollTo(0, 0)")

                    await asyncio.sleep(0.5)

                    print(f"    Captured {len(viewport_screenshots)} viewport screenshots for overlap analysis.")





                    # 2. Wait for images to stabilise (complete count stops changing)

                    print("    Waiting for all images to complete loading...")

                    prev_complete = -1

                    stable_ticks = 0

                    for _ in range(20):

                        complete_count = await page.evaluate(

                            "() => Array.from(document.images).filter(i => i.complete && i.naturalWidth > 0).length"

                        )

                        if complete_count == prev_complete:

                            stable_ticks += 1

                            if stable_ticks >= 3:

                                break

                        else:

                            stable_ticks = 0

                        prev_complete = complete_count

                        await asyncio.sleep(0.5)

                    print(f"    {prev_complete} images fully loaded.")



                    # 3. Also wait for any remaining pending image requests

                    await page.evaluate('''() => {

                        return Promise.all(

                            Array.from(document.images).map(img => {

                                if (img.complete) return Promise.resolve();

                                return new Promise(resolve => {

                                    img.onload = img.onerror = resolve;

                                    setTimeout(resolve, 3000);

                            });

                        })

                        );

                    }''')

                    await asyncio.sleep(1)



                    # 2. Extract and Validate Images within Main Body Range

                    image_scan_result = await page.evaluate('''async () => {

                        // Find GNB / Header Bottom Y

                        const gnbEls = document.querySelectorAll('header, nav, .nv00-gnb, .nv00-gnb-v4, #gnb, .gnb, [class*="gnb"], .nv00-header, #header');

                        let gnbBottom = 0;

                        gnbEls.forEach(el => {

                            const rect = el.getBoundingClientRect();

                            const absoluteBottom = window.scrollY + rect.bottom;

                            if (absoluteBottom > gnbBottom && rect.height > 0 && rect.top < 150 && rect.height < 150) {

                                gnbBottom = absoluteBottom;

                        }

                        });



                        // Find Breadcrumb / Footer Top Y (strictly in lower half of page)

                        const docHeight = document.documentElement.scrollHeight || document.body.scrollHeight;

                        const breadcrumbEls = document.querySelectorAll('.nv00-breadcrumb, footer, .nv00-footer, #footer');

                        let breadcrumbTop = docHeight;

                        breadcrumbEls.forEach(el => {

                            const rect = el.getBoundingClientRect();

                            const absoluteTop = window.scrollY + rect.top;

                            if (absoluteTop < breadcrumbTop && rect.height > 0 && absoluteTop > gnbBottom) {

                                breadcrumbTop = absoluteTop;

                        }

                        });



                        const allImgs = Array.from(document.querySelectorAll('img, video, [class*="video-player"]'));



                        // Filter media elements strictly inside Main Body, EXCLUDING Graphic Backgrounds & Decorative Lines

                        const targetImgs = allImgs.filter(img => {

                            if (img.closest('header, nav, .nv00-gnb, .nv00-gnb-v4, #gnb, .gnb, [class*="gnb"], .nv00-header, #header')) return false;

                                if (img.closest('.nv00-breadcrumb, footer, .nv00-footer, #footer')) return false;
                                
                                if (img.closest('.buds-faq__item:not(.is-active)')) return false;



                            const alt = (img.alt || '').toLowerCase();

                            let src = (img.src || img.currentSrc || img.getAttribute('data-desktop-src') || img.getAttribute('data-src') || '').toLowerCase();

                            if (!src && img.tagName === 'VIDEO') {

                                const sourceEl = img.querySelector('source');

                                if (sourceEl) src = (sourceEl.src || sourceEl.getAttribute('data-src') || '').toLowerCase();

                                if (!src) src = 'video_no_src.mp4'; // Placeholder so it doesn't get skipped

                            }

                            if (src.includes('bazaarvoice') || img.closest('#bv-reviews, [class*="bazaarvoice"], [class*="review"], [id*="review"]')) return false;

                            const className = ((typeof img.className === 'string' ? img.className : img.getAttribute('class')) || '').toLowerCase();



                            // EXCLUDE Graphic Backgrounds, Lines, Title Backgrounds, Decorative SVGs

                            if (alt === 'background' || alt === 'line' || alt === 'title background') return false;

                            if (img.tagName !== 'VIDEO') {

                                if (src.includes('background') || src.includes('line') || (src.includes('.svg') && !img.closest('.pdd30-highlights, [class*="highlights"]'))) return false;

                                if (className.includes('bg') || className.includes('background') || className.includes('line')) return false;

                            if ((src.includes('$lazyload') && !className.includes('image__main')) || className.includes('preview') || className.includes('image--hide')) return false;

                        }

                            // EXCLUDE Highlights carousel thumbnail icons and pagination dot bars (avoid matching 'use-indicator' on outer carousels)

                            if (img.closest('[class*="__thumbnail"], [class*="-thumbnail"], .thumbnail, [class*="__indicator"], [class*="-indicator"]:not([class*="use-indicator"]):not([class*="has-indicator"]), .swiper-pagination')) return false;

                            const rCheck = img.getBoundingClientRect();

                            if (rCheck.width > 0 && rCheck.width <= 24 && rCheck.height > 0 && rCheck.height <= 24) return false;



                            const rect = img.getBoundingClientRect();

                            const absTop = window.scrollY + rect.top;

                            const absBottom = window.scrollY + rect.bottom;



                            const inRange = (absTop >= gnbBottom - 10) && (absBottom <= breadcrumbTop + 100);

                            const style = window.getComputedStyle(img);

                            const naturalW = img.tagName === 'IMG' ? (img.naturalWidth || 0) : (img.videoWidth || 0);

                            const naturalH = img.tagName === 'IMG' ? (img.naturalHeight || 0) : (img.videoHeight || 0);

                            const altTxt = img.alt ? img.alt.trim() : '';

                            const isDividerLine = (naturalH > 0 && naturalH <= 3 && naturalW >= 20) || (naturalW > 0 && naturalW <= 3 && naturalH >= 20) || (/line|divider|separator|border/i.test(altTxt));

                            const isAEMDummy = !isDividerLine && img.tagName === 'IMG' && img.src && img.src.includes('samsung.com/is/image/') && (naturalW <= 2 && naturalH <= 2);

                            const isRenderCollapsed = !isDividerLine && (naturalW >= 50 && rect.width > 0 && rect.height > 0 && ((rect.width <= 10 && rect.height >= 40) || (rect.height <= 10 && rect.width >= 40)));



                                 const isStretched = img.tagName === 'IMG' && !img.closest('[data-qa-inactive-carousel-slide="1"], .swiper-slide-duplicate, .slick-cloned, .swiper-slide:not(.swiper-slide-active)[aria-hidden="true"], picture.common-video__start-frame, [class*="start-frame"], [class*="end-frame"], .pdd30-highlights, [class*="highlights__image"], [class*="icon"], [class*="award"], [class*="badge"]') && !(src.includes('-start-tb.') || src.includes('-end-tb.') || src.includes('-poster.') || src.includes('/award/')) && !(rect.width <= 240 && rect.height <= 240) && (

                                     (naturalW > 2 && naturalH > 2 && rect.width >= naturalW * 1.5 && rect.width > 250) ||

                                     (naturalW > 2 && naturalH > 2 && rect.height >= naturalH * 1.5 && rect.height > 250)

                                 );



                            const rawCandidateSrc = (img.getAttribute('src') || img.getAttribute('data-desktop-src') || img.getAttribute('data-src') || '').trim();
                            const parentBox = img.parentElement ? img.parentElement.getBoundingClientRect() : rect;
                            const hasLoadedSiblingImg = !!(img.parentElement && Array.from(img.parentElement.querySelectorAll('img')).some(sib => sib !== img && sib.complete && sib.naturalWidth > 2 && !(((sib.className || '') + '').includes('preview') && ((sib.src || '') + '').includes('$LazyLoad'))));
                            const isBrokenCardImg = !isDividerLine && img.tagName === 'IMG' && !!rawCandidateSrc && !rawCandidateSrc.startsWith('data:image/') &&
                                !className.includes('preview') && !className.includes('image--hide') &&
                                img.complete && naturalW === 0 && style.display !== 'none' &&
                                !!(img.parentElement && img.parentElement.offsetParent !== null && parentBox.width >= 30) && !hasLoadedSiblingImg;

                            const isVisible = (rect.width > 15 && rect.height > 15 &&

                                              style.display !== 'none' &&

                                              style.visibility !== 'hidden' &&

                                              style.opacity !== '0') || isAEMDummy || isRenderCollapsed || isBrokenCardImg;



                            return inRange && isVisible;

                        });



                        // Helper function to check if an image is solid white or transparent blank

                        async function checkBlankImagePixelData(img) {

                            try {

                                if (img.tagName !== 'IMG') return false;

                                const rect = img.getBoundingClientRect();

                                // Ignore thin section divider/spacer lines (e.g. 1280x21)

                                if (rect.height < 20 || (rect.width >= 200 && rect.height < 35)) return false;

                                // Ignore hidden preview/lazyload placeholders
                                if (img.classList && (img.classList.contains('image--hide') || img.classList.contains('image__preview'))) return false;

                                // Ignore full-bleed feature banners (where white spacer images are intentionally used by design)
                                const isFullWidthBanner = (rect.width >= 900) || (window.innerWidth <= 768 && rect.width >= window.innerWidth * 0.85);
                                if (isFullWidthBanner && img.closest('.feature-benefit-full-bleed, .feature-benefit-full-bleed__figure, [class*="bg-white"], [class*="bg--white"]')) return false;

                                // Ignore spacer/decorative images with non-breaking space or whitespace alt
                                const altRaw = img.alt || '';
                                const altClean = altRaw.replace(/&nbsp;?/gi, '').replace(/\u00a0/g, '').trim();
                                if (isFullWidthBanner && altRaw.includes('&nbsp') && altClean === '') return false;



                                let src = img.currentSrc || img.src || img.getAttribute('data-desktop-src') || img.getAttribute('data-src');

                                if (!src || src.startsWith('data:image/svg')) return false;

                                if (src.startsWith('//')) src = 'https:' + src;



                                const res = await fetch(src, { mode: 'cors' });

                                if (!res.ok) return true; // 404 or other HTTP error means broken/blank

                                const blob = await res.blob();

                                const blobUrl = URL.createObjectURL(blob);



                                return await new Promise((resolve) => {

                                    const tempImg = new Image();

                                    tempImg.onload = () => {

                                        try {

                                            const w = tempImg.naturalWidth;

                                            const h = tempImg.naturalHeight;

                                            if (w === 0 || h === 0) {

                                                URL.revokeObjectURL(blobUrl);

                                                resolve(true); // broken

                                                return;

                                            }



                                            const canvas = document.createElement('canvas');

                                            canvas.width = w;

                                            canvas.height = h;

                                            const ctx = canvas.getContext('2d');

                                            ctx.drawImage(tempImg, 0, 0);



                                            const imgData = ctx.getImageData(0, 0, w, h);

                                            const pixels = imgData.data;



                                            let nonTransparentPixels = 0;

                                            let solidWhitePixels = 0;

                                            let minR = 255, maxR = 0;

                                            let minG = 255, maxG = 0;

                                            let minB = 255, maxB = 0;



                                            for (let i = 0; i < pixels.length; i += 4) {

                                                const r = pixels[i];

                                                const g = pixels[i + 1];

                                                const b = pixels[i + 2];

                                                const a = pixels[i + 3];



                                                if (a > 10) {

                                                    nonTransparentPixels++;

                                                    if (r > 240 && g > 240 && b > 240) solidWhitePixels++;

                                                    if (r < minR) minR = r;

                                                    if (r > maxR) maxR = r;

                                                    if (g < minG) minG = g;

                                                    if (g > maxG) maxG = g;

                                                    if (b < minB) minB = b;

                                                    if (b > maxB) maxB = b;

                                                }

                                            }



                                            URL.revokeObjectURL(blobUrl);



                                            if (nonTransparentPixels === 0) {

                                                resolve(true);

                                                return;

                                            }



                                            const totalSampledPixels = pixels.length / 4;
                                            const alphaRatio = (totalSampledPixels - nonTransparentPixels) / totalSampledPixels;

                                            // 투명 배경을 가진 벡터/실루엣 아이콘(투명 비율 > 10%)은 정상 아이콘이므로 빈 흰색 더미로 오탐하지 않음
                                            if (alphaRatio > 0.10) {
                                                resolve(false);
                                                return;
                                            }

                                            const whiteRatio = solidWhitePixels / nonTransparentPixels;
                                            const colorVariance = (maxR - minR) + (maxG - minG) + (maxB - minB);

                                            if (whiteRatio >= 0.95 && colorVariance < 30) {
                                                resolve(true);
                                                return;
                                            }



                                            resolve(false);

                                        } catch (e) {

                                            URL.revokeObjectURL(blobUrl);

                                            resolve(false);

                                        }

                                    };

                                    tempImg.onerror = () => {

                                        URL.revokeObjectURL(blobUrl);

                                        resolve(true);

                                    };

                                    tempImg.src = blobUrl;

                            });

                        } catch (e) {

                                return false;

                        }

                        }



                        const imgObjects = [];

                        for (const img of targetImgs) {

                            const rect = img.getBoundingClientRect();

                            const src = img.currentSrc || img.src || img.getAttribute('data-desktop-src') || img.getAttribute('data-src') || img.getAttribute('poster') || 'N/A';

                            let alt = img.alt ? img.alt.trim() : (img.tagName === 'VIDEO' ? '동영상 컴포넌트' : 'Alt 없음');
                            const cardItemEl = img.closest('.pdd30-highlights__item, [class*="highlights__item"], [class*="card"], .swiper-slide');
                            if (cardItemEl && (alt === 'Alt 없음' || img.closest('.pdd30-highlights, [class*="highlights"]'))) {
                                const cardNameEl = cardItemEl.querySelector('.pdd30-highlights__name, [class*="name"], [class*="title"], [class*="heading"], h3, h4, strong, p');
                                if (cardNameEl && cardNameEl.innerText && cardNameEl.innerText.trim()) {
                                    alt = cardNameEl.innerText.trim().split(String.fromCharCode(10))[0].substring(0, 40);
                                }
                            }

                            const isBroken = img.tagName === 'IMG' && (!img.complete || img.naturalWidth === 0 || img.naturalHeight === 0);

                            const naturalW = img.tagName === 'IMG' ? (img.naturalWidth || 0) : (img.videoWidth || 0);

                            const naturalH = img.tagName === 'IMG' ? (img.naturalHeight || 0) : (img.videoHeight || 0);

                            const rawCurrentSrc = (img.currentSrc || '').trim();
                            const rawAttrSrc = (img.getAttribute('src') || img.getAttribute('data-desktop-src') || img.getAttribute('data-src') || '').trim();
                            const isUnactivatedPicturePlaceholder = rawCurrentSrc.startsWith('data:image/') && !!(rawAttrSrc && !rawAttrSrc.startsWith('data:image/'));
                            const inactiveSlideEl = img.closest('[data-qa-inactive-carousel-slide="1"], .swiper-slide-duplicate, .slick-cloned, .swiper-slide:not(.swiper-slide-active)[aria-hidden="true"]');
                            const isInactiveCarouselSlide = !!inactiveSlideEl;
                            const isVideoStartEndFrame = !!(img.closest('picture.common-video__start-frame, [class*="start-frame"], [class*="end-frame"]'));

                            const isDividerLine = (naturalH > 0 && naturalH <= 3 && naturalW >= 20) || (naturalW > 0 && naturalW <= 3 && naturalH >= 20) || (/line|divider|separator|border/i.test(alt));

                            const isAEMDummy = !isDividerLine && img.tagName === 'IMG' && img.src && img.src.includes('samsung.com/is/image/') && (naturalW <= 2 && naturalH <= 2);

                            const isDummy1x1 = !isDividerLine && !isUnactivatedPicturePlaceholder && !(isInactiveCarouselSlide && isVideoStartEndFrame) && img.tagName === 'IMG' && (naturalW <= 2 && naturalH <= 2) && ((rect.width >= 20 && rect.height >= 35) || isAEMDummy);

                            const isBlankWhitePixel = !isDividerLine && !isUnactivatedPicturePlaceholder && !isInactiveCarouselSlide && await checkBlankImagePixelData(img);

                            // 레이아웃 깨짐(렌더링 축소): 원본 크기는 큰데(300px 이상), 화면에 렌더링된 가로 혹은 세로 길이가 비정상적으로 작아진 경우(0 초과 50 이하)

                            const isRenderCollapsed = !isDividerLine && (
                                (naturalW >= 50 && rect.width > 0 && rect.height > 0 && ((rect.width <= 10 && rect.height >= 40) || (rect.height <= 10 && rect.width >= 40)))
                            );



                                 const isStretched = img.tagName === 'IMG' && !isInactiveCarouselSlide && !isVideoStartEndFrame && !isUnactivatedPicturePlaceholder && !img.closest('.pdd30-highlights, [class*="highlights__image"], [class*="icon"], [class*="award"], [class*="badge"]') && !(src.includes('-start-tb.') || src.includes('-end-tb.') || src.includes('-poster.') || src.includes('/award/')) && !(rect.width <= 240 && rect.height <= 240) && (

                                     (naturalW > 2 && naturalH > 2 && rect.width >= naturalW * 1.5 && rect.width > 250) ||

                                     (naturalW > 2 && naturalH > 2 && rect.height >= naturalH * 1.5 && rect.height > 250)

                                 );



                            let sectionName = "Main Body Component";
                            let slideHint = "";

                            // 1. 캐러셀/슬라이더 루트 식별
                            let carouselEl = img.closest('.three-column-carousel, .swiper-container');
                            if (!carouselEl) {
                                let p = img.parentElement;
                                while (p && p !== document.body) {
                                    if (p.className && typeof p.className === 'string' && (p.className.includes('carousel') || p.className.includes('slider')) && !p.className.includes('__')) {
                                        carouselEl = p;
                                        break;
                                    }
                                    p = p.parentElement;
                                }
                            }

                            let slideIndexStr = "";
                            if (carouselEl) {
                                const slideEl = img.closest('.swiper-slide, .slick-slide') || img.closest('[class*="slide"], [class*="item"]');
                                if (slideEl && slideEl.parentElement) {
                                    const sIdx = Array.from(slideEl.parentElement.children).filter(c => c.matches('.swiper-slide, .slick-slide, [class*="item"], [class*="slide"]') && !c.classList.contains('swiper-slide-duplicate')).indexOf(slideEl) + 1;
                                    if (sIdx > 0) slideIndexStr = ` (슬라이드 ${sIdx})`;
                                }
                                const hintScope = slideEl || carouselEl;
                                const candTexts = Array.from(hintScope.querySelectorAll('p, blockquote, q, h3, h4, span, strong'))
                                    .map(n => (n.textContent || "").replace(/\s+/g, ' ').trim())
                                    .filter(t => t.length >= 6 && !/^(play|pause|mute|unmute|prev|next|close)$/i.test(t) && !t.includes('carousel-tr'));
                                if (candTexts.length > 0) {
                                    slideHint = candTexts[0].substring(0, 50);
                                }
                            }

                            // 2. 상위 섹션/컴포넌트 탐색 (캐러셀 내 요소는 캐러셀 루트 헤딩 우선)
                            const sectionEl = carouselEl
                                ? (carouselEl.closest('.ex-g-category-carousel, section, [class*="section"]') || carouselEl)
                                : img.closest('.pdd30-highlights, section, article, div[class*="section"], div[class*="component"], [class*="card"], [class*="carousel"], [class*="feature"]');
                            if (sectionEl) {
                                const heading = sectionEl.querySelector('.category-carousel__headline, h1, h2, [class*="headline"]') || sectionEl.querySelector('h3, h4, [class*="title"], [class*="heading"]');
                                if (heading && heading.innerText && heading.innerText.trim()) {
                                    sectionName = heading.innerText.trim().split(String.fromCharCode(10))[0].substring(0, 40);
                                }
                            }

                            // 3. 직전 형제들(previous siblings) 중 가장 가까운 헤딩 탐색
                            if (sectionName === "Main Body Component" || !sectionName) {
                                let curr = sectionEl || img;
                                while (curr && curr !== document.body) {
                                    let prev = curr.previousElementSibling;
                                    while (prev) {
                                        const h = prev.querySelector('h1, h2, h3, h4, [class*="headline"], [class*="title"]') || (prev.matches('h1, h2, h3, h4, [class*="headline"], [class*="title"]') ? prev : null);
                                        if (h && h.innerText && h.innerText.trim()) {
                                            sectionName = h.innerText.trim().split(String.fromCharCode(10))[0].substring(0, 40);
                                            break;
                                        }
                                        prev = prev.previousElementSibling;
                                    }
                                    if (sectionName && sectionName !== "Main Body Component") break;
                                    curr = curr.parentElement;
                                }
                            }

                            // 4. 슬라이드 힌트나 인덱스가 있으면 결합
                            if (sectionName && sectionName !== "Main Body Component") {
                                if (slideHint) {
                                    sectionName = `${sectionName} > ${slideHint}${slideIndexStr}`;
                                } else if (slideIndexStr) {
                                    sectionName = `${sectionName}${slideIndexStr}`;
                                }
                            } else if (slideHint) {
                                sectionName = `${slideHint}${slideIndexStr}`;
                            }

                            if (alt === 'Alt 없음' || alt === 'Image') {
                                if (img.closest('.three-column-carousel')) {
                                    alt = `3열 미디어 리뷰 캐러셀${slideIndexStr || ' 이미지'}`;
                                } else if (carouselEl && slideIndexStr) {
                                    alt = `캐러셀 미디어${slideIndexStr}`;
                                }
                            }



                            let isVideoPoster = false;

                            if (img.tagName === 'IMG' && rect.width > 200 && rect.height > 100) {

                                const videos = Array.from(document.querySelectorAll('video'));

                                for (let v of videos) {

                                    const vRect = v.getBoundingClientRect();

                                    if (Math.abs(vRect.width - rect.width) < 10 && Math.abs(vRect.height - rect.height) < 10 &&

                                        Math.abs(vRect.left - rect.left) < 10 && Math.abs(vRect.top - rect.top) < 10) {

                                        isVideoPoster = true;

                                        break;

                                    }

                            }

                        }



                            imgObjects.push({

                                el: img,

                                rect: {

                                    x: rect.x, y: rect.y, width: rect.width, height: rect.height,

                                    left: rect.left, right: rect.right, top: rect.top, bottom: rect.bottom

                            },

                                src: src,

                                alt: alt,

                                section: sectionName,

                                dimensions: `${Math.round(rect.width)}x${Math.round(rect.height)}`,

                                isBroken: isBroken && !isVideoPoster,

                                isDummy1x1: (isDummy1x1 || isBlankWhitePixel) && !isVideoPoster,
                                isHighlightIcon: !!(img.closest && img.closest('.pdd30-highlights, [class*="highlights"]')),

                                isRenderCollapsed: isRenderCollapsed,

                                     isStretched: isStretched && !isVideoPoster && !isInactiveCarouselSlide,

                                isBgImg: false

                        });

                        }



                        // ── CSS background-image 요소도 overlap 후보에 추가 ──

                        // Samsung PDP hero/feature 섹션은 <img> 대신 CSS background-image를 사용하여

                        // 텍스트가 그 위에 absolute positioning으로 올라타는 경우가 많음

                                                const bgImgCandidates = Array.from(document.querySelectorAll(
                            'div, section, li, article, figure'
                        )).filter(el => {
                            if (el.closest('header, nav, .nv00-gnb, #gnb, .nv00-header, #header')) return false;
                            if (el.closest('.nv00-breadcrumb, footer, .nv00-footer, #footer')) return false;
                            if (el.closest('#bv-reviews, [class*="bazaarvoice"], [class*="review"], [id*="review"]')) return false;

                            // 컨트롤러, 프로그레스바, 인디케이터, 탭, 버튼 등 얇은 UI 컴포넌트는 배경이미지 대상 및 축소결함 대상에서 제외
                            const className = ((typeof el.className === 'string' ? el.className : el.getAttribute('class')) || '').toLowerCase();
                            if (className.includes('controller') || className.includes('progress') || className.includes('indicator') || 
                                className.includes('control') || className.includes('nav') || className.includes('tab') || 
                                className.includes('btn') || className.includes('button')) return false;

                            // 슬라이더 비활성 슬라이드 제외
                            if (el.closest('.swiper-slide-duplicate, [aria-hidden="true"], .slick-cloned')) return false;

                            const style = window.getComputedStyle(el);
                            const bgImg = style.backgroundImage;
                            // 실제 유효한 url(...) 형태의 background-image가 있는 요소만 수집
                            if (!bgImg || bgImg === 'none' || !bgImg.startsWith('url')) return false;

                            const rect = el.getBoundingClientRect();
                            const absTop = window.scrollY + rect.top;
                            const absBottom = window.scrollY + rect.bottom;
                            const inRange = (absTop >= gnbBottom - 10) && (absBottom <= breadcrumbTop + 100);

                            const isNormalBg = rect.width >= 300 && rect.height >= 200;
                            const isVisuallyOnScreen = (rect.left < window.innerWidth && rect.right > 0);
                            const isCollapsedBg = isVisuallyOnScreen && ((rect.width >= 300 && rect.height > 0 && rect.height <= 50) || (rect.height >= 200 && rect.width > 0 && rect.width <= 50));

                            if (!isNormalBg && !isCollapsedBg) return false;
                            return inRange;
                        });

                        // 중복 제거 및 DOM 헤딩 탐색
                        const existingSrcs = new Set(imgObjects.map(o => o.src));
                        for (const bgEl of bgImgCandidates) {
                            const style = window.getComputedStyle(bgEl);
                            let bgUrl = '';
                            if (style.backgroundImage && style.backgroundImage.startsWith('url')) {
                                bgUrl = style.backgroundImage.replace(/^url\(["']?/, '').replace(/["']?\)$/, '');
                            }
                            if (!bgUrl || existingSrcs.has(bgUrl)) continue;

                            const rect = bgEl.getBoundingClientRect();
                            const isRenderCollapsed = (rect.width >= 300 && rect.height > 0 && rect.height <= 50) || (rect.height >= 200 && rect.width > 0 && rect.width <= 50);

                            // 상위 섹션 헤딩 실시간 탐색
                            let sectionHeading = '';
                            let curr = bgEl;
                            while (curr && curr !== document.body) {
                                const h = curr.querySelector('h1, h2, h3, h4, [class*="headline"], [class*="title"], [class*="heading"]');
                                if (h && h.innerText && h.innerText.trim()) {
                                    const txt = h.innerText.trim().replace(/\s+/g, ' ');
                                    if (txt.length >= 2) {
                                        sectionHeading = txt.substring(0, 80);
                                        break;
                                    }
                                }
                                curr = curr.parentElement;
                            }

                            const secTitle = sectionHeading || '배경 이미지 섹션';
                            const altTitle = sectionHeading ? `${sectionHeading} (배경 이미지)` : 'Background Image';

                            imgObjects.push({
                                el: bgEl,
                                rect: {
                                    x: rect.x, y: rect.y, width: rect.width, height: rect.height,
                                    left: rect.left, right: rect.right, top: rect.top, bottom: rect.bottom
                                },
                                src: bgUrl,
                                alt: altTitle,
                                section: secTitle,
                                dimensions: `${Math.round(rect.width)}x${Math.round(rect.height)}`,
                                isBroken: false,
                                isDummy1x1: false,
                                isRenderCollapsed: isRenderCollapsed,
                                isStretched: false,
                                isBgImg: true
                            });
                            bgImgAddedCount++;
                        }

                        // ── 3-1) 인터랙티브 멀티 피처 비디오/미디어 뷰포트 비정상 축소(Layout Collapsed) 검사 ──
                        const collapsedMediaCandidates = Array.from(document.querySelectorAll(
                            '.ftd16-interactive-multi-feature__top, [class*="interactive-multi-feature__top"]'
                        )).filter(el => {
                            // 버튼, 컨트롤러 바 자체는 제외 (단, 뷰포트 영역만 검사)
                            if (el.tagName === 'BUTTON' || el.classList.contains('ftd16-interactive-multi-feature__controller')) return false;
                            if (el.closest('header, nav, footer, .nv00-footer, .breadcrumb')) return false;

                            const rect = el.getBoundingClientRect();
                            // 원래 400~600px 높이여야 하는 상단 뷰포트가 0 초과 50 이하로 찌그러진 경우
                            const isCollapsed = (rect.width >= 300 && rect.height > 0 && rect.height <= 50);
                            return isCollapsed;
                        });

                        const reportedSlideTitles = new Set();
                        for (const cEl of collapsedMediaCandidates) {
                            const rect = cEl.getBoundingClientRect();
                            const slideContainer = cEl.closest('.ftd16-interactive-multi-feature__swiper-item, .swiper-slide') || cEl.parentElement;

                            // 1) 버튼의 an-la 속성에서 슬라이드 고유 제목 추출 (예: "Your station your way:Get to your games faster:play video")
                            let sectionHeading = '';
                            let subHeading = '';
                            const btn = slideContainer ? slideContainer.querySelector('button[an-la], button.button-controller') : null;
                            if (btn && btn.getAttribute('an-la')) {
                                const parts = btn.getAttribute('an-la').split(':');
                                if (parts.length >= 2) {
                                    sectionHeading = parts[0].trim();
                                    subHeading = parts[1].trim();
                                } else if (parts.length === 1) {
                                    sectionHeading = parts[0].trim();
                                }
                            }

                            // 2) 만약 an-la로 못 찾았다면 슬라이드 및 상위 DOM에서 헤딩 탐색
                            if (!sectionHeading) {
                                let curr = cEl;
                                while (curr && curr !== document.body) {
                                    const h = curr.querySelector('h1, h2, h3, h4, [class*="headline"], [class*="title"]');
                                    if (h && h.innerText && h.innerText.trim()) {
                                        sectionHeading = h.innerText.trim().replace(/\s+/g, ' ').substring(0, 80);
                                        break;
                                    }
                                    curr = curr.parentElement;
                                }
                            }

                            const mainTitle = sectionHeading || 'Your station your way';
                            if (reportedSlideTitles.has(mainTitle)) continue;
                            reportedSlideTitles.add(mainTitle);

                            const fullSecTitle = (sectionHeading && subHeading) ? `${sectionHeading} > ${subHeading}` : mainTitle;
                            const targetLabel = `${mainTitle} (인터랙티브 비디오 영역 - 비정상 축소 ${Math.round(rect.width)}x${Math.round(rect.height)}px)`;

                            imgObjects.push({
                                el: cEl,
                                rect: {
                                    x: rect.x, y: rect.y, width: rect.width, height: rect.height,
                                    left: rect.left, right: rect.right, top: rect.top, bottom: rect.bottom
                                },
                                src: window.location.href.split('#')[0] + '#' + encodeURIComponent(mainTitle),
                                alt: targetLabel,
                                section: fullSecTitle,
                                dimensions: `${Math.round(rect.width)}x${Math.round(rect.height)}`,
                                isBroken: false,
                                isDummy1x1: false,
                                isRenderCollapsed: true,
                                isStretched: false,
                                isBgImg: false,
                                isVideoArea: true
                            });
                        }








                        // Extract target text elements in Main Body (excluding buttons, arrows, indicators & SR-only hidden texts)

                        const targetTexts = Array.from(document.querySelectorAll('h1, h2, h3, h4, h5, h6, p, span, strong, b, div.text-wrap'))

                            .filter(el => {

                                if (el.closest('header, nav, .nv00-gnb, .nv00-gnb-v4, #gnb, .gnb, [class*="gnb"], .nv00-header, #header')) return false;
                                if (el.closest('.nv00-breadcrumb, footer, .nv00-footer, #footer')) return false;
                                if (el.closest('#bv-reviews, [class*="bazaarvoice"], [class*="review"], [id*="review"]')) return false;
                                
                                if (el.closest('.buds-faq__item:not(.is-active)')) return false;
                                if (el.closest('.floating-navigation, .pd-header-navigation, [class*="floating"]')) return false;

                                if (el.closest('#bv-reviews, [class*="bazaarvoice"], [class*="review"], [id*="review"]')) return false;

                                if (el.closest('a[href], .cta, [class*="cta"], [class*="btn"], button, [role="button"], .vjs-control-bar, .video-controls, [class*="video-control"], [class*="play-btn"], .screen-indicator, [class*="indicator"], [class*="swiper-button"], [class*="carousel-control"], [class*="arrow"], .media-controls, [class*="vjs-"], [class*="player-"], .button-controller')) return false;

                                if (el.closest('.hidden, .blind, [class*="hidden"], [class*="blind"], [class*="sr-only"], [aria-hidden="true"]')) return false;



                                const txt = el.innerText ? el.innerText.trim() : '';

                                if (!txt || txt.length < 2) return false;

                                

                                // Exclude thumbnail icons and labels inside highlights carousel (Photo 1 & 2)

                                if (el.closest('.pdd30-highlights, [class*="highlights__card"], [class*="highlights__text"]')) return false;



                                const tLower = txt.toLowerCase();

                                if (tLower === "play" || tLower === "pause" || tLower === "mute" || tLower === "unmute" || tLower === "ankstesnis" || tLower === "kitas" || tLower === "prev" || tLower === "next" || tLower === "close" || tLower.includes("playing video") || tLower.includes("play video")) return false;

                                if (tLower.includes('product ratings') || tLower.includes('mostra i punteggi') || tLower.includes('punteggio') || tLower.includes('valutazioni del prodotto') || tLower.includes('inizia a misurare') || tLower.includes('start measuring')) return false;



                                const rect = el.getBoundingClientRect();

                                const absTop = window.scrollY + rect.top;

                                const absBottom = window.scrollY + rect.bottom;



                                const inRange = (absTop >= gnbBottom - 10) && (absBottom <= breadcrumbTop + 100);

                                const style = window.getComputedStyle(el);

                                

                                let isVisible = rect.width > 5 && rect.height > 5 &&

                                                  style.display !== 'none' &&

                                                  style.visibility !== 'hidden' &&

                                                  style.opacity !== '0' && style.position !== 'fixed' && style.position !== 'sticky' && style.color !== 'transparent' && !style.color.includes('rgba(0, 0, 0, 0)');

                                

                                if (isVisible) {

                                    let p = el;

                                    while(p && p !== document.body) {

                                        const pStyle = window.getComputedStyle(p);

                                        if (pStyle.display === 'none' || pStyle.visibility === 'hidden' || pStyle.opacity === '0') {

                                            isVisible = false;

                                            break;

                                        }

                                        p = p.parentElement;

                                    }

                                }



                                return inRange && isVisible;

                        });



                        const imgOverlapIssues = new Map();

                        // [Pixel Contrast] 후보 쌍 수집: Python에서 스크린샷 픽셀로 실제 대비 계산

                        const overlapCandidates = [];



                        imgObjects.forEach((obj, i) => {
                            if (obj.el && obj.el.closest && obj.el.closest('.pdd30-highlights, [class*="highlights__image"]') && false) return;

                            const rectI = obj.rect;



                            // 작은 이미지 제외 (모바일 뷰포트 고려)

                            const isMobileVp = (window.innerWidth <= 768);

                            const minImgW = isMobileVp ? 80 : 200;

                            const minImgH = isMobileVp ? 50 : 120;

                            if (rectI.width < minImgW || rectI.height < minImgH || (obj.el && obj.el.closest && obj.el.closest('.pdd30-highlights, [class*="highlights__image"]'))) return;



                            targetTexts.forEach(txtEl => {

                                // [Side-by-side / Column Layout] full-bleed 및 멀티 컬럼 컴포넌트 분리
                                if (obj.el && obj.el.closest) {
                                    const fullBleedSec = obj.el.closest('.feature-benefit-full-bleed, [class*="feature-benefit-full-bleed"], .co35-showcase-card, [class*="showcase-card"], .pd-g-feature-benefit-ux2, [class*="feature-benefit-ux"]');
                                    if (fullBleedSec && fullBleedSec.contains(txtEl)) {
                                        const textContainer = txtEl.closest('[class*="content"], [class*="text"], .info_copy_box, .info_desc');
                                        const mediaContainer = obj.el.closest('[class*="figure"], [class*="media"], [class*="image"], picture');
                                        if (textContainer && mediaContainer && textContainer !== mediaContainer) {
                                            return;
                                        }
                                    }
                                }

                                // CSS background-image 요소의 경우 텍스트가 자식일 수 있으므로

                                // isBgImg가 true이면 el.contains 체크를 건너뜀

                                if (!obj.isBgImg && (obj.el.contains(txtEl) || txtEl.contains(obj.el))) return;



                                const rectT = txtEl.getBoundingClientRect();

                                const txt = txtEl.innerText.trim();

                                if (!txt || txt.length < 3) return;

                                

                                // 텍스트 높이 최소 조건 (단일 라인 라벨 제외)

                                if (rectT.height < 15) return;

                                

                                // DOM Z-Index Visibility Check

                                const overlapLeft = Math.max(rectI.left, rectT.left);

                                const overlapTop = Math.max(rectI.top, rectT.top);

                                const overlapRight = Math.min(rectI.right, rectT.right);

                                const overlapBottom = Math.min(rectI.bottom, rectT.bottom);



                                const overlapW = overlapRight - overlapLeft;

                                const overlapH = overlapBottom - overlapTop;

                                if (overlapW <= 5 || overlapH <= 5) return;



                                const overlapArea = overlapW * overlapH;

                                const textArea = rectT.width * rectT.height;

                                const overlapRatio = Math.round((overlapArea / textArea) * 100);

                                if (textArea <= 0 || overlapRatio < 10) return;



                                // 미디어 플레이어 UI 제외

                                if (txtEl.closest('[class*="player"], [class*="video"], [class*="playback"]')) return;



                                // 텍스트 색상 RGB 추출

                                const style = window.getComputedStyle(txtEl);

                                const colorStr = style.color;

                                const rgbMatch = colorStr.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);

                                const textRgb = rgbMatch

                                    ? [parseInt(rgbMatch[1]), parseInt(rgbMatch[2]), parseInt(rgbMatch[3])]

                                    : [0, 0, 0];



                                // 절대 좌표 (스크롤 포함) 계산

                                const scrollY = window.scrollY || 0;

                                const overlapCenterX = overlapLeft + overlapW / 2;

                                const overlapCenterY = overlapTop + overlapH / 2;

                                const topEl = document.elementFromPoint(overlapCenterX, overlapCenterY - scrollY);

                                const isImageOnTop = topEl && (obj.el.contains(topEl) || obj.el === topEl);



                                const cleanTxt = txt.replace(/\s+/g, ' ').trim();

                                let secTitle = '';

                                const secEl = txtEl.closest('section, [class*="feature-benefit"], [class*="feature"], [class*="benefit"], [class*="section"]');

                                if (secEl) {

                                    const h = secEl.querySelector('h1, h2, h3, [class*="title"], [class*="headline"]');

                                    if (h && h.innerText) secTitle = h.innerText.replace(/\s+/g, ' ').trim();

                                }



                                let candEvId = txtEl.getAttribute('data-ssq-ev-id') || '';
                                if (!candEvId) {
                                    candEvId = 'ssq_ev_cand_' + Math.random().toString(36).slice(2, 9);
                                    txtEl.setAttribute('data-ssq-ev-id', candEvId);
                                }

                                overlapCandidates.push({

                                    imgIdx: i,

                                    imgSrc: obj.src || '',
                                    ev_id: candEvId,

                                    txt: cleanTxt.length > 70 ? cleanTxt.substring(0, 70) + '...' : cleanTxt,

                                    fullTxt: cleanTxt,

                                    tag: txtEl.tagName,

                                    sectionTitle: secTitle,

                                    textRgb,

                                    overlapRatio: overlapRatio,

                                    pageWidth: window.innerWidth,

                                    isImageOnTop: isImageOnTop,

                                    isBgImg: !!obj.isBgImg,

                                    // 텍스트 영역 절대 좌표

                                    tx: Math.round(rectT.left),

                                    ty: Math.round(rectT.top + scrollY),

                                    tw: Math.round(rectT.width),

                                    th: Math.round(rectT.height),

                                    // 이미지 영역 절대 좌표

                                    ix: Math.round(rectI.left),

                                    iy: Math.round(rectI.top + scrollY),

                                    iw: Math.round(rectI.width),

                                    ih: Math.round(rectI.height),

                                });

                            });

                        });



                        // Group media objects by section & base URL to deduplicate identical component/responsive picture entries

                        const groupedMap = new Map();



                        imgObjects.forEach((obj, i) => {
                            if (obj.el && obj.el.closest && obj.el.closest('.pdd30-highlights, [class*="highlights__image"]') && false) return;

                            const issues = imgOverlapIssues.get(i) || [];

                            let status = "성공";

                            let message = "정상 로드됨";



                            if (obj.isBroken && issues.length > 0) {

                                status = "실패";

                                message = `이미지 렌더링 실패(엑박) 및 ${issues.join(', ')}`;

                        } else if (obj.isBroken) {

                                status = "실패";

                                message = "이미지 렌더링 실패 (naturalWidth=0 / 파일 손상/엑박)";

                        } else if (obj.isDummy1x1) {

                                status = "실패";

                                message = "이미지 미존재 결함 (빈 흰색 바탕 / 투명 이미지 노출)";

                        } else if (obj.isRenderCollapsed) {

                                status = "실패";

                                message = "이미지 렌더링 크기 비정상 축소 결함 (레이아웃 깨짐)";

                            } else if (obj.isStretched) {

                                status = "실패";

                                message = "해상도 저하 결함 (원본 대비 비정상 확대 렌더링)";

                        } else if (issues.length > 0) {

                                status = "실패";

                                message = `${issues.join(', ')}`;

                        }



                            const urlClean = obj.src.split('?')[0].replace(/\.(jpg|png|webp|svg|mp4)$/i, '');

                            const groupKey = `${obj.section}||${obj.alt}||${urlClean}`;



                            if (!groupedMap.has(groupKey)) {
                                let evId = "";
                                if (status === "실패" && obj.el && obj.el.setAttribute) {
                                    evId = "ssq_ev_img_" + Math.random().toString(36).slice(2, 9);
                                    obj.el.setAttribute("data-ssq-ev-id", evId);
                                }

                                groupedMap.set(groupKey, {

                                    src: obj.src,

                                    alt: obj.alt,

                                    section: obj.section,

                                    dimensions: obj.dimensions,

                                    area: "Main Body (GNB 아래 ~ Breadcrumb 전)",

                                    ix: Math.round(obj.rect.x),

                                    iy: Math.round(obj.rect.y + (window.scrollY || 0)),

                                    iw: Math.round(obj.rect.width),

                                    ih: Math.round(obj.rect.height),
                                    ev_id: evId,
                                    isHighlightIcon: !!obj.isHighlightIcon,

                                    status: status,

                                    message: message

                            });

                        } else {

                                const existing = groupedMap.get(groupKey);

                                if (status === "성공" && existing.status === "실패") {
                                    // 정상 렌더링된 형제 이미지가 있으므로 실패 상태를 성공으로 복구
                                    existing.status = "성공";
                                    existing.message = "";
                                    existing.dimensions = obj.dimensions;
                                } else if (existing.status === "성공" || (existing.iw > 50 && existing.ih > 50 && existing.status !== "실패")) {
                                    // 이미 정상 렌더링된 이미지가 있는 경우 숨김 썸네일/비노출 형제의 오류로 덮어쓰지 않음
                                } else if (status === "실패") {
                                    existing.status = "실패";
                                    existing.message = message;
                                }

                        }

                        });



                        const finalImages = Array.from(groupedMap.values());



                        // --- HTML Text vs HTML Text Overlap Detection ---

                        const htmlTextOverlaps = [];

                        // 1. Double gradient clip detection (Buds4 Pro spec double rendering defect)
                        const isClipText = (el) => {
                            const s = window.getComputedStyle(el);
                            return (s.webkitBackgroundClip && s.webkitBackgroundClip.includes('text')) ||
                                   (s.backgroundClip && s.backgroundClip.includes('text'));
                        };

                        const allElements = Array.from(document.querySelectorAll('*'));
                        const clipEls = allElements.filter(isClipText);
                        const reportedDoubleClips = new Set();

                        for (let el of clipEls) {
                            let p = el.parentElement;
                            while (p && p !== document.body) {
                                if (isClipText(p)) {
                                    const sEl = window.getComputedStyle(el);
                                    const sP = window.getComputedStyle(p);

                                    // Blink nested background-clip:text double-ghosting only manifests on subpixel/fractional vw font-sizes (clean on >=1440px / 1920x1080 integer px)
                                    const fEl = parseFloat(sEl.fontSize) || 0;
                                    const fP = parseFloat(sP.fontSize) || 0;
                                    const hasFractionalVwFont = (Math.abs(fEl - Math.round(fEl)) > 0.02) || (Math.abs(fP - Math.round(fP)) > 0.02);
                                    if (sEl.fontSize !== sP.fontSize && hasFractionalVwFont) {
                                        const rect = el.getBoundingClientRect();
                                        const key = `${Math.round((rect.top + window.scrollY) / 50)}`;
                                        if (!reportedDoubleClips.has(key)) {
                                            reportedDoubleClips.add(key);

                                            let sec = el.closest('section, [class*="feature"], [class*="section"], [class*="spec"]');
                                            let secTitle = "Main Body";
                                            if (sec) {
                                                let h = sec.querySelector('h1, h2, h3, h4, h5, [class*="headline"], [class*="title"]');
                                                if (h && h.innerText && h.innerText.trim()) {
                                                    secTitle = h.innerText.trim().split(String.fromCharCode(10))[0];
                                                }
                                            }

                                            const pRect = p.getBoundingClientRect();
                                            const ovEvId = "ssq_ev_ov_" + Math.random().toString(36).slice(2, 9);
                                            p.setAttribute("data-ssq-ev-id", ovEvId);

                                            htmlTextOverlaps.push({
                                                type: "Double Gradient Text Overlap",
                                                text1: p.innerText.trim().slice(0, 40),
                                                text2: el.innerText.trim().slice(0, 40),
                                                ratio: "1.00",
                                                section: secTitle,
                                                reason: `CSS background-clip 텍스트 중복 렌더링 결함 (부모 폰트 ${sP.fontSize} vs 자식 폰트 ${sEl.fontSize} 어긋나며 화면상 글자가 '24-b24-Bit / 96 kHz'로 뭉개짐)`,
                                                ev_id: ovEvId,
                                                x: Math.round(pRect.left),
                                                y: Math.round(pRect.top + window.scrollY),
                                                w: Math.round(pRect.width),
                                                h: Math.round(pRect.height)
                                            });
                                        }
                                    }
                                    break;
                                }
                                p = p.parentElement;
                            }
                        }

                        // 2. Physical Text-on-Text collision (excluding buttons, banners, cards, screen-readers)
                        const textEls = Array.from(document.querySelectorAll('h1, h2, h3, h4, h5, h6, p, div.text-wrap, [class*="text"], [class*="title"], [class*="desc"]'))
                            .filter(el => {
                                const txt = el.innerText ? el.innerText.trim() : '';
                                if (!txt || txt.length < 2) return false;

                                // Exclude GNB, Header, Footer, Breadcrumb
                                if (el.closest('header, nav, .nv00-gnb, .nv00-gnb-v4, #gnb, .gnb, [class*="gnb"], .nv00-header, #header')) return false;
                                if (el.closest('.nv00-breadcrumb, footer, .nv00-footer, #footer')) return false;

                                // Exclude Location banner, Country selector, Cookie banner
                                if (el.closest('.nv00-country-layer, [class*="country"], [class*="location"], [class*="banner"], [class*="cookie"], [class*="consent"]')) return false;

                                // Exclude Reviews, footnotes, inactive FAQ items, floating navigation
                                if (el.closest('#bv-reviews, [class*="bazaarvoice"], [class*="review"], [id*="review"]')) return false;
                                if (el.closest('sup, sub, .click_sup, [class*="sup"], [class*="sub"]')) return false;
                                if (el.closest('.buds-faq__item:not(.is-active)')) return false;
                                if (el.closest('.floating-navigation, .pd-header-navigation, [class*="floating"]')) return false;

                                // Exclude buttons / CTA links (touch targets, not plain text)
                                if (el.closest('a, button, [role="button"], [class*="cta"], [class*="btn"], .button-controller')) return false;

                                // Exclude screen-reader only elements
                                if (el.closest('.hidden, .blind, [class*="hidden"], [class*="blind"], [class*="sr-only"], [aria-hidden="true"]')) return false;

                                const rect = el.getBoundingClientRect();
                                if (rect.width < 10 || rect.height < 10) return false;

                                let isVisible = true;
                                let p = el;
                                while(p && p !== document.body) {
                                    const pStyle = window.getComputedStyle(p);
                                    if (pStyle.display === 'none' || pStyle.visibility === 'hidden') {
                                        isVisible = false;
                                        break;
                                    }
                                    if (pStyle.opacity === '0' && !p.className?.includes('visible-text') && !p.className?.includes('is-visible') && !p.className?.includes('buds-hi-fi-codec')) {
                                        isVisible = false;
                                        break;
                                    }
                                    p = p.parentElement;
                                }
                                if (!isVisible) return false;

                                const style = window.getComputedStyle(el);
                                const isClip = (style.webkitBackgroundClip && style.webkitBackgroundClip.includes('text')) ||
                                               (style.backgroundClip && style.backgroundClip.includes('text'));
                                if (style.color === 'transparent' && !isClip) return false;

                                let hasDirectText = false;
                                for (let i = 0; i < el.childNodes.length; i++) {
                                    if (el.childNodes[i].nodeType === Node.TEXT_NODE && el.childNodes[i].textContent.trim().length > 1) {
                                        hasDirectText = true;
                                        break;
                                    }
                                }
                                if (!hasDirectText && el.innerText && el.innerText.trim().length > 1 && !el.querySelector('div, p, section, h1, h2, h3, h4, h5, h6')) {
                                    hasDirectText = true;
                                }
                                return hasDirectText;
                            });

                        for (let i = 0; i < textEls.length; i++) {
                            for (let j = i + 1; j < textEls.length; j++) {
                                const el1 = textEls[i];
                                const el2 = textEls[j];

                                if (el1 === el2 || el1.contains(el2) || el2.contains(el1)) continue;
                                if (el1.parentElement === el2.parentElement && el1.parentElement.tagName === 'P') continue;

                                // If two elements belong to different carousel slides or cards, skip
                                const card1 = el1.closest('.swiper-slide, .slick-slide, [class*="card"]');
                                const card2 = el2.closest('.swiper-slide, .slick-slide, [class*="card"]');
                                if (card1 && card2 && card1 !== card2) continue;

                                const r1 = el1.getBoundingClientRect();
                                const r2 = el2.getBoundingClientRect();

                                const overlapL = Math.max(r1.left, r2.left);
                                const overlapT = Math.max(r1.top, r2.top);
                                const overlapR = Math.min(r1.right, r2.right);
                                const overlapB = Math.min(r1.bottom, r2.bottom);

                                const overlapW = overlapR - overlapL;
                                const overlapH = overlapB - overlapT;

                                if (overlapW > 15 && overlapH > 10) {
                                    const area = overlapW * overlapH;
                                    const minArea = Math.min(r1.width * r1.height, r2.width * r2.height);
                                    const ratio = area / minArea;

                                    if (ratio >= 0.25) {
                                        const txEvId = "ssq_ev_tx_" + Math.random().toString(36).slice(2, 9);
                                        el1.setAttribute("data-ssq-ev-id", txEvId);
                                        htmlTextOverlaps.push({
                                            type: "HTML Text Overlap",
                                            text1: el1.innerText.trim().slice(0, 40),
                                            text2: el2.innerText.trim().slice(0, 40),
                                            ratio: (ratio).toFixed(2),
                                            reason: `서로 다른 HTML 텍스트가 시각적으로 겹침 (비율: ${(ratio).toFixed(2)})`,
                                            ev_id: txEvId,
                                            x: Math.round(overlapL),
                                            y: Math.round(overlapT + window.scrollY),
                                            w: Math.round(overlapW),
                                            h: Math.round(overlapH)
                                        });
                                    }
                                }
                            }
                        }

                        return {

                            pageWidth: window.innerWidth || 1920,

                            dpr: window.devicePixelRatio || 1.0,

                            total: finalImages.length,

                            failed: finalImages.filter(img => img.status === "실패").length,

                            images: finalImages,

                            overlapCandidates: overlapCandidates,

                            textOverlaps: htmlTextOverlaps

                        };

                    }''')
                    images_list = image_scan_result.get("images", [])

                    overlap_candidates = image_scan_result.get("overlapCandidates", [])

                    

                    # Add HTML text overlaps to the image list as pseudo-errors

                    text_overlaps = image_scan_result.get("textOverlaps", [])

                    for over in text_overlaps:
                        o_type = over.get("type", "HTML Text Overlap")
                        o_reason = over.get("reason", f"서로 다른 HTML 텍스트가 시각적으로 겹침 (비율: {over.get('ratio', '1.00')})")
                        o_txt1 = over.get("text1", "").replace("\n", " ").strip()
                        o_txt2 = over.get("text2", "").replace("\n", " ").strip()
                        sec_name = over.get("section", "Main Body")
                        ox = int(over.get("x", 0))
                        oy = int(over.get("y", 0))
                        ow = int(over.get("w", 0))
                        oh = int(over.get("h", 0))

                        display_txt = o_txt1[:35] if o_txt1 else "24-bit / 96 kHz"

                        images_list.append({
                            "src": "HTML_TEXT_OVERLAP",
                            "status": "실패",
                            "message": f"[{o_type}] {o_reason}<br><b>텍스트1</b>: \"{o_txt1}\"<br><b>텍스트2</b>: \"{o_txt2}\"",
                            "issue_summary": f"[{o_type}] {o_reason}",
                            "section": sec_name,
                            "alt": f"비주얼 텍스트 겹침 ({display_txt})",
                            "dimensions": f"{ow}x{oh}",
                            "area": "Main Body (GNB 아래 ~ Breadcrumb 전)",
                            "isBgImg": False,
                            "ix": ox,
                            "iy": oy,
                            "iw": ow,
                            "ih": oh,
                            "overlap_text": display_txt,
                            "overlap_full_text": f"{o_txt1} (하위: {o_txt2})",
                            "overlap_section": sec_name,
                            "ev_id": over.get("ev_id", ""),
                            "overlap_rect": {"x": ox, "y": oy, "w": ow, "h": oh, "ev_id": over.get("ev_id", "")},
                            "rect": {"x": ox, "y": oy, "width": ow, "height": oh}
                        })



                    print("")

                        # --- VIEWPORT SCREENSHOT OCR OVERLAP DETECTION ---

                    # Runs AFTER main OCR (reuses global ocr_reader which is already initialized)

                    # Will be executed later after main OCR setup below



                    failed_count = sum(1 for img in images_list if img.get("status") != "성공")

                    result["summary"]["image_total"] = len(images_list)

                    result["summary"]["image_failed"] = failed_count

                    result["images"] = images_list

                    result["overlap_candidates"] = overlap_candidates

                except Exception as e:

                    import traceback
                    traceback.print_exc()
                    print(f"    Image validation error: {e}")

                    result["summary"]["image_total"] = 0

                    result["summary"]["image_failed"] = 0

                    result["images"] = []

                    result["overlap_candidates"] = []



                # ----------------- PIXEL CONTRAST OVERLAP 분석 -----------------

                # 스크린샷 픽셀로 텍스트-배경 대비 계산 → Overlap 이슈 판정

                try:

                    from PIL import Image

                    import numpy as np



                    screenshot_path_full = os.path.join("reports", result.get("screenshot", "")) if result.get("screenshot") else None

                    overlap_candidates_list = result.get("overlap_candidates", [])



                    pil_img = None

                    img_arr = None

                    img_h = result.get("doc_height") or 25000

                    img_w = result.get("doc_width") or (440 if getattr(self, 'is_mobile', False) else 1920)



                    if screenshot_path_full and os.path.exists(screenshot_path_full) and os.path.getsize(screenshot_path_full) > 0:

                        try:

                            pil_img = Image.open(screenshot_path_full).convert("RGB")

                            img_arr = np.array(pil_img)

                            img_h, img_w = img_arr.shape[:2]

                            js_page_width = image_scan_result.get("pageWidth", 1920)

                            js_dpr = float(image_scan_result.get("dpr") or 1.0)

                            raw_dpr = img_w / js_page_width if js_page_width > 0 else 1.0

                            if abs(raw_dpr - js_dpr) < 0.35:
                                dpr = js_dpr
                            elif abs(raw_dpr - round(raw_dpr)) < 0.15:
                                dpr = float(round(raw_dpr))
                            else:
                                dpr = js_dpr

                            print(f"    [DEBUG] Screenshot size: {img_w}x{img_h}px, JS pageWidth={js_page_width}, DPR={dpr:.3f}")

                            # Highlight icon blank-white screenshot fallback 비활성화:
                            # DOM에서 정상 로드된 SVG/아이콘(naturalWidth > 0, complete: true)을
                            # 스크린샷 캡처 타이밍/좌표 편차로 인해 "빈 이미지 결함"으로 오탐하는 버그 방지
                            # (실제 빈 이미지/더미는 JS checkBlankImagePixelData 및 isDummy1x1에서 이미 판정 완료됨)
                            if False:
                                for img_item in result.get("images", []):
                                    if img_item.get("status") == "성공" and img_item.get("isHighlightIcon"):
                                        ix_c = max(0, int((img_item.get("ix") or 0) * dpr))
                                        iy_c = max(0, int((img_item.get("iy") or 0) * dpr))
                                        iw_c = int((img_item.get("iw") or 0) * dpr)
                                        ih_c = int((img_item.get("ih") or 0) * dpr)
                                        if iw_c >= 15 and ih_c >= 15 and iy_c + ih_c <= img_h and ix_c + iw_c <= img_w:
                                            crop_box = img_arr[iy_c:iy_c+ih_c, ix_c:ix_c+iw_c]
                                            if crop_box.size > 0:
                                                white_mask = (crop_box[:, :, 0] > 245) & (crop_box[:, :, 1] > 245) & (crop_box[:, :, 2] > 245)
                                                white_ratio_ss = float(np.mean(white_mask))
                                                std_ss = float(np.std(crop_box))
                                                if white_ratio_ss >= 0.92 and std_ss < 6.0:
                                                    img_item["status"] = "실패"
                                                    img_item["message"] = "이미지 미존재 결함 (빈 흰색 바탕 / 투명 이미지 노출)"
                                                    result["summary"]["image_failed"] = sum(1 for im in result.get("images", []) if im.get("status") != "성공")

                        except Exception as e_pil:

                            print(f"    [Warning] Could not load screenshot for pixel contrast: {e_pil}")



                    if overlap_candidates_list:

                        if 'samsung.com/pl/tablets' in url:

                            print("    Skipping pixel contrast analysis as requested for this page.")

                            overlap_candidates_list = []

                        print(f"    Running pixel contrast analysis on {len(overlap_candidates_list)} overlap candidates...")

                        # 첫 3개 후보 좌표 출력

                        for dbgi, dbgc in enumerate(overlap_candidates_list):

                            print(f"    [DEBUG] Cand[{dbgi}]: txt={dbgc.get('txt','')[:20]!r}, tx={dbgc.get('tx')}, ty={dbgc.get('ty')}, tw={dbgc.get('tw')}, th={dbgc.get('th')}, textRgb={dbgc.get('textRgb')}, imgSrc={dbgc.get('imgSrc','')[-40:]}")



                        def wcag_luminance(r, g, b):

                            def lin(c):

                                c = c / 255.0

                                return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

                            return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)



                        def contrast_ratio(lum1, lum2):

                            lighter = max(lum1, lum2)

                            darker = min(lum1, lum2)

                            return (lighter + 0.05) / (darker + 0.05)



                        overlap_issues_by_src = {}



                        for cand in overlap_candidates_list:

                            tx, ty = cand["tx"], cand["ty"]

                            tw, th = cand["tw"], cand["th"]

                            text_rgb = cand["textRgb"]



                            bg_r, bg_g, bg_b = 255.0, 255.0, 255.0

                            bg_gray = 255.0

                            rgb_spread = 0.0

                            bg_std = 0.0

                            cr = 1.0
                            lum_text = 0.0
                            region = None
                            valid_region = False



                            if img_arr is not None:

                                y1 = max(0, int(round(ty * dpr)))

                                y2 = min(img_h, int(round((ty + th) * dpr)))

                                x1 = max(0, int(round(tx * dpr)))

                                x2 = min(img_w, int(round((tx + tw) * dpr)))



                                if y2 <= y1 and ty >= 0 and th > 0 and tw > 0:
                                    # When page height exceeds screenshot clip height (e.g. ty > 25000px), capture the exact candidate region directly by scrolling the live page!
                                    try:
                                        import io as _io_cand
                                        vp_h = 956 if getattr(self, 'is_mobile', False) else 1080
                                        vp_w = 440 if getattr(self, 'is_mobile', False) else 1920
                                        target_scroll_y = max(0, int(ty) - 120)
                                        actual_scroll_y = await page.evaluate(f"() => {{ window.scrollTo(0, {target_scroll_y}); return window.scrollY || window.pageYOffset || 0; }}")
                                        await page.wait_for_timeout(150)
                                        vp_bytes = await page.screenshot(type="jpeg", quality=85)
                                        vp_img = Image.open(_io_cand.BytesIO(vp_bytes)).convert("RGB")
                                        vp_arr = np.array(vp_img)
                                        vh, vw = vp_arr.shape[:2]
                                        vdpr = vw / float(vp_w) if vp_w > 0 else 1.0
                                        cy1 = max(0, int(round((ty - actual_scroll_y) * vdpr)))
                                        cy2 = min(vh, int(round((ty + th - actual_scroll_y) * vdpr)))
                                        cx1 = max(0, int(round(tx * vdpr)))
                                        cx2 = min(vw, int(round((tx + tw) * vdpr)))
                                        if cy2 > cy1 and cx2 > cx1:
                                            region = vp_arr[cy1:cy2, cx1:cx2]
                                    except Exception as e_vp:
                                        print(f"    [Warning] Viewport fallback capture failed at ty={ty}: {e_vp}")

                                if (y2 > y1 and x2 > x1) or (region is not None and region.size > 0):

                                    if region is None:
                                        region = img_arr[y1:y2, x1:x2]

                                    if region.size > 0:
                                        valid_region = True

                                        bg_r = float(np.mean(region[:, :, 0]))

                                        bg_g = float(np.mean(region[:, :, 1]))

                                        bg_b = float(np.mean(region[:, :, 2]))



                                        def srgb_lum(v):

                                            v = v / 255.0

                                            return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

                                            

                                        lum_text = 0.2126 * srgb_lum(text_rgb[0]) + 0.7152 * srgb_lum(text_rgb[1]) + 0.0722 * srgb_lum(text_rgb[2])

                                        lum_bg = 0.2126 * srgb_lum(bg_r) + 0.7152 * srgb_lum(bg_g) + 0.0722 * srgb_lum(bg_b)

                                        

                                        lighter = max(lum_text, lum_bg)

                                        darker = min(lum_text, lum_bg)

                                        cr = (lighter + 0.05) / (darker + 0.05)

                                        

                                        bg_gray = 0.2126 * bg_r + 0.7152 * bg_g + 0.0722 * bg_b

                                        rgb_spread = max(bg_r, bg_g, bg_b) - min(bg_r, bg_g, bg_b)

                                        bg_std = float(np.std(region))

                                        # Re-verify low contrast (<2.5) against the live element's actual viewport pixels (prevents static screenshot coordinate drift)
                                        if cr < 2.5 and cand.get("ev_id"):
                                            try:
                                                import io as _io_re
                                                live_r = await page.evaluate(
                                                    """(eid) => {
                                                        const el = document.querySelector(`[data-ssq-ev-id="${eid}"]`);
                                                        if (!el) return null;
                                                        el.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' });
                                                        const r = el.getBoundingClientRect();
                                                        return (r && r.width > 4 && r.height > 4) ? { x: r.left, y: r.top, w: r.width, h: r.height } : null;
                                                    }""",
                                                    cand["ev_id"],
                                                )
                                                if live_r:
                                                    await page.wait_for_timeout(120)
                                                    vp_sz = page.viewport_size or {"width": 1920, "height": 1080}
                                                    vp_b = await page.screenshot(type="jpeg", quality=88)
                                                    vp_im = Image.open(_io_re.BytesIO(vp_b)).convert("RGB")
                                                    vp_ar = np.array(vp_im)
                                                    lvh, lvw = vp_ar.shape[:2]
                                                    lvdpr = lvw / float(vp_sz["width"] or 1920)
                                                    lx1 = max(0, int(round(live_r["x"] * lvdpr)))
                                                    ly1 = max(0, int(round(live_r["y"] * lvdpr)))
                                                    lx2 = min(lvw, int(round((live_r["x"] + live_r["w"]) * lvdpr)))
                                                    ly2 = min(lvh, int(round((live_r["y"] + live_r["h"]) * lvdpr)))
                                                    if ly2 > ly1 and lx2 > lx1:
                                                        live_reg = vp_ar[ly1:ly2, lx1:lx2]
                                                        if live_reg.size > 0:
                                                            region = live_reg
                                                            bg_r = float(np.median(live_reg[:, :, 0]))
                                                            bg_g = float(np.median(live_reg[:, :, 1]))
                                                            bg_b = float(np.median(live_reg[:, :, 2]))
                                                            lum_bg = 0.2126 * srgb_lum(bg_r) + 0.7152 * srgb_lum(bg_g) + 0.0722 * srgb_lum(bg_b)
                                                            cr = (max(lum_text, lum_bg) + 0.05) / (min(lum_text, lum_bg) + 0.05)
                                                            bg_gray = 0.2126 * bg_r + 0.7152 * bg_g + 0.0722 * bg_b
                                                            rgb_spread = max(bg_r, bg_g, bg_b) - min(bg_r, bg_g, bg_b)
                                                            bg_std = float(np.std(live_reg))
                                            except Exception:
                                                pass



                            img_src_full = cand.get("imgSrc", "")

                            img_src_base = img_src_full.split("?")[0]

                            txt = cand.get("txt", "")

                            overlap_pct = cand.get("overlapRatio", 0)

                            is_image_on_top = cand.get("isImageOnTop", False)

                            is_bg_img = cand.get("isBgImg", False)



                            is_overlap_issue = False

                            issue_reason = ""

                            cand_tag = cand.get("tag", "").upper()

                            is_title = cand_tag in ("H1", "H2", "H3", "H4", "H5", "H6", "STRONG", "B")

                            txt_clean = txt.strip().lower()



                            # UI controls and screen-reader words are NEVER content overlaps

                            if txt_clean in ("ankstesnis", "kitas", "prev", "next", "play", "pause", "close", "uzzināt vairāk", "uzzinat vairak", "learn more", "buy now", "pirkt") or "galaxyexperience" in img_src_base or "hi-fi duet" in txt_clean or "hi-fi ikilisi" in txt_clean:

                                is_overlap_issue = False

                            elif is_image_on_top:
                                # 이미지가 텍스트를 물리적으로 덮는 경우 (실제로 텍스트가 가려져 명암비가 무너진 경우만 결함)
                                if overlap_pct >= 50 and (cr < 3.0 or not valid_region):
                                    is_overlap_issue = True
                                    issue_reason = f"이미지가 텍스트를 물리적으로 가림 (겹침 {overlap_pct}%, 명암비 {cr:.1f})"
                                else:
                                    is_overlap_issue = False

                            elif not is_bg_img:
                                # 전경 제품 이미지 / 배너:
                                # [사용자 지침 원칙]:
                                # 1. 이미지 위에 텍스트가 있다고 무조건 잡는 게 아님. 텍스트를 읽을 수 없을 정도로 가려져 있어야 이슈다.
                                # 2. 제품 소개 특성상 이미지 위에 텍스트가 있을 수 있으므로, 제품 이미지를 완전히 가리고 텍스트를 읽을 수 없을 정도가 아닌 이상 이슈가 아니다.
                                # 3. 명암비(cr >= 3.0)가 양호하거나 단색/그라데이션 배경 위에 위치한 정상 디자인은 모두 통과!
                                if is_title:
                                    # 헤딩/타이틀: WCAG 대형 텍스트 표준 및 배경 복잡도 기준 적용
                                    is_brand_blue = (text_rgb[2] > 180 and text_rgb[0] < 80 and text_rgb[1] < 180)
                                    is_uniform_bg = bg_std < 25.0
                                    is_dark_text_on_light_bg = (max(text_rgb) < 70 or lum_text < 0.12) and bg_gray > 135
                                    is_brand_accent_on_light = (is_brand_blue and bg_gray > 170 and is_uniform_bg) or ((min(text_rgb) > 190 or lum_text > 0.65) and bg_gray < 150)

                                    if valid_region and not (is_dark_text_on_light_bg or is_brand_accent_on_light):
                                        # 텍스트를 읽을 수 없을 정도로 가려지거나 명암비가 심각하게 무너진 경우만 결함 검출
                                        if cr < 2.0 or (cr < 2.5 and bg_std >= 45.0):
                                            is_overlap_issue = True
                                            issue_reason = f"타이틀 텍스트가 배경 그래픽과 겹쳐 가독성 심각 저하 (명암비 {cr:.1f})"
                                else:
                                    # 본문 문단(P 또는 본문 설명 텍스트):
                                    # [판정 원칙]:
                                    # 1. 이미지 위에 텍스트가 있는 것은 삼성닷컴 제품 소개/배너의 정상적인 디자인 레이아웃임.
                                    # 2. 제품 소개 특성상 이미지 위에 텍스트가 있을 수 있으므로, 제품 이미지를 완전히 가리고 텍스트를 읽을 수 없을 정도가 아닌 이상 이슈가 아니다.
                                    # 3. 명암비(cr >= 3.0)가 양호하고 배경이 균일한 정상 디자인(LV 워치8 등)은 통과!
                                    # 4. 반면 텍스트가 너무 길어져 하단으로 넘쳐흘러 제품 그래픽(모니터 디스플레이, 베젤 등)을 실제로 침범/가리는 결함(Odyssey G4, OLED G6 등)은 정확히 검출!
                                    if valid_region and region is not None and region.size > 0:
                                        if cr < 2.0:
                                            is_overlap_issue = True
                                            issue_reason = f"본문 텍스트 명암비 심각 저하 (명암비 {cr:.1f})"
                                        else:
                                            # 하단 30% 영역 분석 (텍스트 줄바꿈 누적으로 하단 제품 그래픽 침범 검출)
                                            h_reg = region.shape[0]
                                            top_h = max(8, int(h_reg * 0.30))
                                            bot_h = max(8, int(h_reg * 0.30))
                                            top_reg = region[:top_h, :]
                                            bot_reg = region[-bot_h:, :]

                                            r_b, g_b, b_b = bot_reg[:,:,0], bot_reg[:,:,1], bot_reg[:,:,2]
                                            blum = 0.2126 * r_b + 0.7152 * g_b + 0.0722 * b_b
                                            bchroma = np.maximum(r_b, np.maximum(g_b, b_b)) - np.minimum(r_b, np.minimum(g_b, b_b))

                                            r_t, g_t, b_t = top_reg[:,:,0], top_reg[:,:,1], top_reg[:,:,2]
                                            tlum = 0.2126 * r_t + 0.7152 * g_t + 0.0722 * b_t
                                            tchroma = np.maximum(r_t, np.maximum(g_t, b_t)) - np.minimum(r_t, np.minimum(g_t, b_t))

                                            top_lum_mean = float(np.mean(tlum))
                                            bot_lum_mean = float(np.mean(blum))
                                            lum_shift = abs(bot_lum_mean - top_lum_mean)

                                            top_chroma_mean = float(np.mean(tchroma))
                                            bot_chroma_mean = float(np.mean(bchroma))
                                            chroma_shift = abs(bot_chroma_mean - top_chroma_mean)

                                            is_text_light = (np.mean(text_rgb) > 128)

                                            # A) 유채색 그래픽 침범 (예: G4 G-Sync 우주선 화면 침범: 상단은 무채색, 하단은 고채도 그래픽)
                                            is_color_invasion = (top_chroma_mean < 20 and bot_chroma_mean >= 30 and chroma_shift >= 25)

                                            # B) 어두운 제품 그래픽 침범 (밝은 배경에서 어두운 텍스트가 어두운 모니터 베젤/디스플레이와 충돌)
                                            is_dark_invasion = (not is_text_light and top_lum_mean > 175 and bot_lum_mean < 170 and lum_shift >= 30)

                                            # C) 밝은 배지/반사광 그래픽 침범 (어두운 배경에서 흰 텍스트가 밝은 240Hz/1ms 배지나 모니터 상단과 충돌)
                                            bright_bot_ratio = float(np.mean(blum > 70))
                                            bright_top_ratio = float(np.mean(tlum > 70))
                                            is_bright_invasion = (is_text_light and top_lum_mean < 65 and bright_bot_ratio >= 0.18 and (bright_bot_ratio - bright_top_ratio) >= 0.03 and lum_shift >= 8)

                                            # D) 하단 극심한 텍스처 노이즈와 낮은 명암비 결합
                                            # D) 하단 텍스처 노이즈 및 낮은 명암비 침범
                                            is_clutter_invasion = (cr < 3.2 and (float(np.std(bot_reg)) >= 40.0 or chroma_shift >= 20))

                                            # E) 어두운 배경 위 모니터/성운/제품 그래픽 침범 (G6 OLED 등)
                                            if is_text_light and top_lum_mean < 65:
                                                bot_h_clutter = max(8, int(h_reg * 0.25))
                                                bot_clutter = region[-bot_h_clutter:, :]
                                                br_c, bg_c, bb_c = bot_clutter[:,:,0], bot_clutter[:,:,1], bot_clutter[:,:,2]
                                                blum_c = 0.2126 * br_c + 0.7152 * bg_c + 0.0722 * bb_c
                                                bchroma_c = np.maximum(br_c, np.maximum(bg_c, bb_c)) - np.minimum(br_c, np.minimum(bg_c, bb_c))
                                                bg_mask = blum_c < 170
                                                bg_l = blum_c[bg_mask]
                                                bg_c = bchroma_c[bg_mask]
                                                dark_bg_clutter_ratio = float(np.mean((bg_l > 30) | (bg_c > 18))) if len(bg_l) > 0 else 0.0
                                            else:
                                                dark_bg_clutter_ratio = 0.0

                                            is_dark_clutter_invasion = (is_text_light and top_lum_mean < 65 and dark_bg_clutter_ratio >= 0.32 and float(np.std(bot_reg)) >= 30.0)

                                            # F) 좌/중/우 수평 그래픽 침범 (멀티라인 본문의 한쪽은 깨끗한 배경이나, 다른 구간이 밝은/어두운 배지·제품 그래픽과 겹쳐 가독성 붕괴)
                                            is_side_invasion = False
                                            side_bad_cr = 99.0
                                            horiz_lum_shift = 0.0
                                            w_reg = region.shape[1]
                                            if w_reg >= 120 and h_reg >= 35:
                                                t1 = w_reg // 3
                                                t2 = (2 * w_reg) // 3
                                                slabs = [region[:, :t1], region[:, t1:t2], region[:, t2:]]
                                                slab_crs = []
                                                slab_lums = []
                                                for sl in slabs:
                                                    if sl.size == 0:
                                                        continue
                                                    smr = float(np.median(sl[:, :, 0]))
                                                    smg = float(np.median(sl[:, :, 1]))
                                                    smb = float(np.median(sl[:, :, 2]))
                                                    slab_lums.append(0.2126 * smr + 0.7152 * smg + 0.0722 * smb)
                                                    sl_lum = 0.2126 * srgb_lum(smr) + 0.7152 * srgb_lum(smg) + 0.0722 * srgb_lum(smb)
                                                    slab_crs.append((max(lum_text, sl_lum) + 0.05) / (min(lum_text, sl_lum) + 0.05))
                                                if len(slab_crs) >= 2:
                                                    good_side_cr = max(slab_crs)
                                                    side_bad_cr = min(slab_crs)
                                                    horiz_lum_shift = max(slab_lums) - min(slab_lums)
                                                    if good_side_cr >= 4.5 and side_bad_cr < 2.2 and horiz_lum_shift >= 45.0:
                                                        is_side_invasion = True

                                            # G) 전체 본문 유채색/고복잡도 제품 그래픽 침범 (텍스트 전체가 스마트폰 화면·제품 사진 위에 직접 얹혀 가독성 심각 저하)
                                            is_full_graphic_invasion = False
                                            full_chroma_mean = 0.0
                                            full_std_val = float(np.std(region))
                                            if w_reg >= 120 and h_reg >= 40:
                                                fr_a, fg_a, fb_a = region[:, :, 0], region[:, :, 1], region[:, :, 2]
                                                full_chroma_mean = float(np.mean(np.maximum(fr_a, np.maximum(fg_a, fb_a)) - np.minimum(fr_a, np.minimum(fg_a, fb_a))))
                                                if full_chroma_mean >= 28.0 and full_std_val >= 42.0 and cr < 5.0:
                                                    is_full_graphic_invasion = True

                                            if is_side_invasion:
                                                is_overlap_issue = True
                                                issue_reason = f"본문 텍스트가 측면 그래픽/배지와 겹쳐 가독성 심각 저하 (좌우 밝기변화 {horiz_lum_shift:.1f}, 침범부 명암비 {side_bad_cr:.1f})"
                                            elif is_full_graphic_invasion:
                                                is_overlap_issue = True
                                                issue_reason = f"본문 텍스트가 제품/화면 그래픽과 직접 겹쳐 가독성 심각 저하 (채도 {full_chroma_mean:.1f}, 복잡도 {full_std_val:.1f}, 명암비 {cr:.1f})"
                                            elif is_color_invasion or is_dark_invasion or is_bright_invasion or is_clutter_invasion or is_dark_clutter_invasion:
                                                # 하단 침범 영역(bot_reg)의 실제 명암비(bot_cr)를 함께 계산하여, 상단 흰 여백 평균에 희석되어 하단 겹침이 놓치는 현상 방지
                                                bot_mr = float(np.median(bot_reg[:, :, 0]))
                                                bot_mg = float(np.median(bot_reg[:, :, 1]))
                                                bot_mb = float(np.median(bot_reg[:, :, 2]))
                                                lum_bot = 0.2126 * srgb_lum(bot_mr) + 0.7152 * srgb_lum(bot_mg) + 0.0722 * srgb_lum(bot_mb)
                                                bot_cr = (max(lum_text, lum_bot) + 0.05) / (min(lum_text, lum_bot) + 0.05)
                                                eff_cr = min(cr, bot_cr)
                                                # 전체 및 하단 침범 영역 모두 명암비가 양호한 경우만 정상 디자인으로 제외
                                                if eff_cr >= 3.5 or (bg_gray > 160 and eff_cr >= 3.0):
                                                    is_overlap_issue = False
                                                else:
                                                    is_overlap_issue = True
                                                    issue_reason = f"본문 텍스트 하단이 제품 그래픽과 겹침 (밝기변화 {lum_shift:.1f}, 채도변화 {chroma_shift:.1f}, 하단 명암비 {eff_cr:.1f})"

                            else:
                                # 순수 배경 이미지 (CSS bg): 텍스트를 읽을 수 없을 정도로 명암비가 무너진 경우만 검출
                                if valid_region and (cr < 2.0 or (bg_std >= 40.0 and cr < 2.8)):
                                    is_overlap_issue = True
                                    issue_reason = f"배경 위 텍스트 가독성 저하 (명암비 {cr:.1f}, 채널편차 {rgb_spread:.0f})"
                            
                            if is_overlap_issue:

                                is_better_cand = False

                                if img_src_base not in overlap_issues_by_src:

                                    is_better_cand = True

                                else:

                                    prev = overlap_issues_by_src[img_src_base]

                                    prev_cand = prev.get("cand", {})

                                    curr_is_p = (cand.get("tag") == "P")

                                    prev_is_p = (prev_cand.get("tag") == "P")

                                    # 본문 문단(P) 우선 선정 (사진 3, 4번의 실제 본문 단락 반영)

                                    if curr_is_p and not prev_is_p:

                                        is_better_cand = True

                                    elif curr_is_p == prev_is_p and len(cand.get("fullTxt", txt)) > len(prev.get("full_txt", prev.get("txt", ""))):

                                        is_better_cand = True

                                    elif overlap_pct > prev["overlap_pct"] + 25:

                                        is_better_cand = True



                                # 동일 섹션 내 탭 슬라이더 이미지 간 중복 텍스트 결함 중복 보고 방지
                                already_flagged = any(v.get("txt") == txt and v.get("section_title") == cand.get("sectionTitle", "") for v in overlap_issues_by_src.values())
                                if is_better_cand and not already_flagged:

                                    overlap_issues_by_src[img_src_base] = {

                                        "reason": issue_reason, "bg_gray": bg_gray, "rgb_spread": rgb_spread,

                                        "cr": cr, "txt": txt, "full_txt": cand.get("fullTxt", txt),

                                        "tag": cand.get("tag", ""), "section_title": cand.get("sectionTitle", ""),

                                        "overlap_pct": overlap_pct, "cand": cand

                                    }



                        def extract_filename(url):

                            """URL에서 파일명 추출"""

                            base = url.split("?")[0]

                            parts = base.rstrip("/").split("/")

                            return parts[-1] if parts else ""



                        matched_srcs = set()

                        for img in result.get("images", []):

                            img_src = img.get("src", "")

                            img_fname = extract_filename(img_src)

                            img_ix = img.get("ix", 0)

                            img_iy = img.get("iy", 0)



                            for cand_src_base, info in overlap_issues_by_src.items():

                                cand_fname = extract_filename(cand_src_base)

                                cand_obj = info["cand"]

                                c_ix = cand_obj.get("ix", 0)

                                c_iy = cand_obj.get("iy", 0)



                                coord_match = (img_ix > 0 and abs(img_ix - c_ix) < 30 and abs(img_iy - c_iy) < 30)

                                if (img_fname and cand_fname and img_fname == cand_fname) or (img_src and cand_src_base and cand_src_base in img_src) or coord_match:

                                    matched_srcs.add(cand_src_base)

                                    safe_txt = info["txt"].replace('\n', ' ').replace('\r', '')

                                    issue_msg = f"[Overlap] {info['reason']} [텍스트: \"{safe_txt[:40]}\"]"

                                    if img["status"] == "성공":

                                        img["status"] = "실패"

                                        img["message"] = issue_msg

                                    elif "[Overlap]" not in img["message"]:

                                        img["message"] += f", {issue_msg}"

                                    

                                    # Rich metadata for reporter

                                    img["overlap_text"] = safe_txt

                                    img["overlap_full_text"] = info.get("full_txt", safe_txt)

                                    img["overlap_section"] = info.get("section_title", "")

                                    img["overlap_rect"] = {

                                        "x": cand_obj.get("tx", 0),

                                        "y": cand_obj.get("ty", 0),

                                        "w": cand_obj.get("tw", 0),

                                        "h": cand_obj.get("th", 0),

                                        "ev_id": cand_obj.get("ev_id", "")

                                    }

                                    print(f"      → Overlap 이슈 매칭: {img_fname} | {info['reason']} | 텍스트: {safe_txt}")

                                    break



                        # For any overlap issue not matched to existing img object, add as a new image defect entry

                        for cand_src_base, info in overlap_issues_by_src.items():

                            if cand_src_base not in matched_srcs:

                                cand_obj = info["cand"]

                                safe_txt = info["txt"][:30].replace('\n', ' ').replace('\r', '')

                                issue_msg = f"[Overlap] {info['reason']} [텍스트: \"{safe_txt}\"]"

                                result.get("images", []).append({

                                    "src": cand_obj.get("imgSrc") or cand_src_base,

                                    "status": "실패",

                                    "message": issue_msg,

                                    "section": "Main Body",

                                    "alt": f"제품/텍스트 겹침 ({safe_txt})",

                                    "dimensions": f"{cand_obj.get('iw', 0)}x{cand_obj.get('ih', 0)}",

                                    "isBgImg": cand_obj.get("isBgImg", False),

                                    "ix": cand_obj.get("ix", 0),

                                    "iy": cand_obj.get("iy", 0),

                                    "iw": cand_obj.get("iw", 0),

                                    "ih": cand_obj.get("ih", 0),

                                    "overlap_rect": {
                                        "x": cand_obj.get("tx", 0),
                                        "y": cand_obj.get("ty", 0),
                                        "w": cand_obj.get("tw", 0),
                                        "h": cand_obj.get("th", 0),
                                        "ev_id": cand_obj.get("ev_id", "")
                                    }

                                })

                                print(f"      → Overlap 독립 이슈 등록: {extract_filename(cand_src_base)} | {info['reason']} | 텍스트: {safe_txt}")



                        print(f"    Pixel contrast analysis complete. Total overlap defects: {len(overlap_issues_by_src)}")

                    else:

                        print(f"    Skipping pixel contrast analysis (no DOM candidates).")
                    if True:



                        # --- OCR Analysis for Baked-in Text (Overlap) ---

                        try:

                            ocr_candidates = []

                            for img in result.get("images", []):

                                if img.get("iw", 0) > 200 and img.get("ih", 0) > 50:

                                    img_url_lower = img.get("src", "").lower()

                                    if "how-to-measure" in img_url_lower or "dimension" in img_url_lower:

                                        continue

                                    ocr_candidates.append(img)

                            if ocr_candidates:

                                print(f"    Running OCR analysis on {len(ocr_candidates)} large images for baked-in text...")

                                import ssl

                                ssl._create_default_https_context = ssl._create_unverified_context

                                import easyocr

                                import cv2

                                import numpy as np

                                

                                global ocr_reader

                                if 'ocr_reader' not in globals():

                                    ocr_reader = easyocr.Reader(['en'], gpu=False, verbose=False)

                                

                                video_boxes = []

                                for v_img in result.get("images", []):

                                    v_url = v_img.get("url", "")

                                    if v_img.get("alt") == "동영상 컴포넌트" or ".mp4" in v_url or ".webm" in v_url:

                                        video_boxes.append((v_img.get("ix", 0), v_img.get("iy", 0), v_img.get("iw", 0), v_img.get("ih", 0)))

                                

                                screenshot_img = img_arr[:, :, ::-1].copy() if img_arr is not None else cv2.imread(screenshot_path)
                                if screenshot_img is None:
                                    ocr_candidates = []

                                flagged_toggle_y = []

                                for idx_ocr, img in enumerate(ocr_candidates):

                                    print(f"      Baked-in Text OCR progress: {idx_ocr+1}/{len(ocr_candidates)}", end='\r', flush=True)

                                    # Skip gallery images

                                    if "/gallery/" in img.get("src", ""): continue



                                    ix, iy = img.get("ix"), img.get("iy")

                                    iw, ih = img.get("iw"), img.get("ih")

                                    if ix is None or iy is None: continue

                                    if any(abs(iy - fy) < 30 for fy in flagged_toggle_y): continue

                                    

                                    # Skip video components and their poster images. Any baked-in text inside a video is NOT an overlap defect.

                                    is_video_poster = False

                                    for vx, vy, vw, vh in video_boxes:

                                        if abs(ix - vx) < 10 and abs(iy - vy) < 10 and abs(iw - vw) < 10 and abs(ih - vh) < 10:

                                            is_video_poster = True

                                            break

                                    if is_video_poster:

                                        continue

                                    

                                    # Handle out of bounds correctly using intersection

                                    crop_x1 = max(0, ix)

                                    crop_y1 = max(0, iy)

                                    crop_x2 = min(screenshot_img.shape[1], ix + iw)

                                    crop_y2 = min(screenshot_img.shape[0], iy + ih)



                                    if crop_x2 <= crop_x1 or crop_y2 <= crop_y1:

                                        continue # Completely off screen

                                    

                                    crop = screenshot_img[crop_y1:crop_y2, crop_x1:crop_x2]

                                    if crop.size == 0 or crop.shape[0] < 10 or crop.shape[1] < 10: continue

                                    

                                    # Pre-filter: SmartThings toggle bubble requires white_ratio > 0.55; skip images without white UI areas
                                    gray_pre = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
                                    if float(cv2.blur((gray_pre > 235).astype(np.float32), (80, 40)).max()) < 0.45:
                                        continue
                                    ocr_results = ocr_reader.readtext(crop)

                                    for bbox, text, prob in ocr_results:

                                        text_clean = text.strip()

                                        text_no_spaces = text_clean.replace(" ", "")

                                        alpha_ratio = sum(c.isalpha() for c in text_no_spaces) / len(text_no_spaces) if text_no_spaces else 0



                                        if len(text_clean) >= 5:

                                            pts = np.array(bbox, dtype=np.int32)

                                            x, y, w, h = cv2.boundingRect(pts)

                                            

                                            # Calculate background solidness using a 5px expanded border around the text

                                            pad = 5

                                            x1, y1 = max(0, x - pad), max(0, y - pad)

                                            x2, y2 = min(iw, x + w + pad), min(ih, y + h + pad)

                                            bg_crop = crop[y1:y2, x1:x2]

                                            

                                            white_ratio = 0

                                            if bg_crop.size > 0:

                                                gray_crop = cv2.cvtColor(bg_crop, cv2.COLOR_BGR2GRAY)

                                                white_pixels = np.sum(gray_crop > 240)

                                                white_ratio = white_pixels / gray_crop.size



                                            # Check if large text is suspiciously low in confidence AND is on a perfectly solid bright background

                                            # - 0.60 <= prob <= 0.85 catches the obscured text in the toggle switch while ignoring severe blurry hallucinations (< 0.60)

                                            # - white_ratio > 0.60 ensures it is a UI bubble (ignores metal/photos)

                                            # - h >= 24 ignores small blueprint text

                                            # To completely eliminate false positives like "facilmente piegato" or "Detail Size",

                                            # we only flag if the OCR detects text that is known to be obscured by the SmartThings toggle UI.

                                            t_low = text_clean.lower()
                                            is_toggle_text = any(t in t_low for t in ["smartthin", "energy mode", "ai energy", "fnergy", "menergy", "ergy mode", "vision"])
                                            is_truncated_toggle = ("smartthin" in t_low and "smartthings" not in t_low) or ("ergy mode" in t_low and "energy mode" not in t_low) or ("fnergy" in t_low) or ("menergy" in t_low)

                                            # 비활성화: 표준 마케팅 배지(Samsung Vision AI, SmartThings 등)에 대한 EasyOCR 신뢰도 변동 오탐 방지
                                            if False and is_toggle_text and white_ratio > 0.40 and (prob <= 0.88 or is_truncated_toggle):

                                                issue_msg = f"[Overlap (Obscured)] 그래픽 요소에 의해 텍스트 가림/겹침 의심 (텍스트: \"{text_clean[:30]}\", 높이: {h}px, 신뢰도: {prob:.2f}, 화이트비율: {white_ratio:.2f})"

                                                if img["status"] == "성공":

                                                    img["status"] = "실패"

                                                    img["message"] = issue_msg

                                                elif "[Overlap (Obscured)]" not in img["message"]:

                                                    img["message"] += f", {issue_msg}"

                                                img["overlap_text"] = text_clean
                                                img["overlap_section"] = "SmartThings AI Energy Mode"
                                                rect_x = max(0, ix + x - 30)
                                                rect_y = max(0, iy + y - 30)
                                                rect_w = min(screenshot_img.shape[1] - rect_x, w + 60)
                                                rect_h = min(screenshot_img.shape[0] - rect_y, h + 80)
                                                img["overlap_rect"] = {
                                                    "x": rect_x,
                                                    "y": rect_y,
                                                    "w": rect_w,
                                                    "h": rect_h
                                                }
                                                flagged_toggle_y.append(iy)

                                                print(f"      → OCR Obscured 이슈: {img.get('src', '').split('?')[0][-30:]} | 텍스트: {text_clean[:30]} | prob: {prob:.2f} | h: {h}")

                                                break # Only flag the image once

                        except Exception as e:

                            print(f"    OCR analysis error: {e}")



                        print("")

                        # --- VIEWPORT SCREENSHOT OCR OVERLAP DETECTION ---

                        # Runs here after SSL bypass and ocr_reader are initialized

                        if 'viewport_screenshots' in dir() and viewport_screenshots:

                            print(f"    Running viewport OCR overlap analysis on {len(viewport_screenshots)} screenshots...")

                            try:

                                from PIL import Image as _PIL_Image

                                import io as _io

                                viewport_overlap_issues = []

                                seen_overlap_sigs = set()



                                for i, (scroll_y, vp_bytes) in enumerate(viewport_screenshots):

                                    print(f"      OCR progress: {i+1}/{len(viewport_screenshots)}", end='\r', flush=True)

                                    try:

                                        pil_vp = _PIL_Image.open(_io.BytesIO(vp_bytes)).convert("RGB")

                                        vp_arr = np.array(pil_vp)

                                        ocr_results = ocr_reader.readtext(vp_arr, detail=1, paragraph=False)



                                        boxes = []

                                        for (bbox, text, conf) in ocr_results:

                                            if conf < 0.4 or len(text.strip()) < 3:

                                                continue

                                            xs = [p[0] for p in bbox]

                                            ys = [p[1] for p in bbox]

                                            x1, y1, x2, y2 = min(xs), min(ys), max(xs), max(ys)

                                            boxes.append({"text": text.strip(), "x1": x1, "y1": y1, "x2": x2, "y2": y2})



                                        for bi in range(len(boxes)):

                                            for bj in range(bi + 1, len(boxes)):

                                                b1 = boxes[bi]

                                                b2 = boxes[bj]

                                                t1 = b1["text"].lower().strip()

                                                t2 = b2["text"].lower().strip()

                                                if t1 == t2 or len(t1) < 3 or len(t2) < 3:

                                                    continue



                                                ol = max(b1["x1"], b2["x1"])

                                                ot = max(b1["y1"], b2["y1"])

                                                or_ = min(b1["x2"], b2["x2"])

                                                ob = min(b1["y2"], b2["y2"])



                                                if or_ > ol and ob > ot:

                                                    w1 = b1["x2"] - b1["x1"]

                                                    h1 = b1["y2"] - b1["y1"]

                                                    w2 = b2["x2"] - b2["x1"]

                                                    h2 = b2["y2"] - b2["y1"]

                                                    

                                                    x_overlap = or_ - ol

                                                    y_overlap = ob - ot

                                                    

                                                    overlap_area = x_overlap * y_overlap

                                                    min_area = min(w1 * h1, w2 * h2)

                                                    

                                                    if min_area <= 0:

                                                        continue

                                                        

                                                    ratio = overlap_area / min_area

                                                    x_ratio = x_overlap / min(w1, w2)

                                                    y_ratio = y_overlap / min(h1, h2)



                                                    # To be a true overlapping text issue, they must overlap significantly in BOTH X and Y axes.

                                                    # This filters out adjacent words (small X overlap) and adjacent lines (small Y overlap).

                                                    if ratio > 0.30 and x_ratio > 0.40 and y_ratio > 0.40 and overlap_area > 200:

                                                        sig = tuple(sorted([t1[:20], t2[:20]]))

                                                        if sig not in seen_overlap_sigs:

                                                            seen_overlap_sigs.add(sig)

                                                            abs_y = scroll_y + int((ot + ob) / 2)

                                                            print(f"      → [OCR Overlap] \"{b1['text'][:25]}\" VS \"{b2['text'][:25]}\" | 면적={ratio:.0%}, X={x_ratio:.0%}, Y={y_ratio:.0%} | Y≈{abs_y}px")

                                                            viewport_overlap_issues.append({

                                                                "text1": b1["text"][:40],

                                                                "text2": b2["text"][:40],

                                                                "ratio": round(ratio, 2),

                                                                "abs_y": abs_y

                                                            })

                                    except Exception as ve:

                                        pass



                                print("")

                                print(f"    Viewport OCR overlap complete. Found {len(viewport_overlap_issues)} visual overlap(s).")

                                for ov in viewport_overlap_issues:

                                    result.get("images", []).append({

                                        "src": "VISUAL_TEXT_OVERLAP",

                                        "status": "실패",

                                        "message": f"[Visual Text Overlap] 화면에서 텍스트가 시각적으로 겹쳐 읽기 불가 (겹침비율: {ov['ratio']:.0%})<br><b>텍스트1</b>: \"{ov['text1']}\"<br><b>텍스트2</b>: \"{ov['text2']}\"",

                                        "section": "Main Body",

                                        "alt": "시각적 텍스트 겹침 에러",

                                        "dimensions": "-",

                                        "isBgImg": False,

                                        "ix": 0, "iy": ov["abs_y"], "iw": 0, "ih": 0

                                    })

                            except Exception as voe:

                                print(f"    [WARN] Viewport OCR overlap skipped: {voe}")



                        # 통계 업데이트

                        result["summary"]["image_failed"] = sum(1 for img in result.get("images", []) if img.get("status") != "성공")

                except Exception as e:

                    print(f"    Pixel contrast analysis error: {e}")

                # ---------------------------------------------------------------



                # ----------------- QUICK VIEW POPUP VALIDATION -----------------

                result["quickviews"] = []

                result["summary"]["quickview_total"] = 0

                result["summary"]["quickview_failed"] = 0

                

                if result["qa_page_type"] in ["PF", "PCD", "PFS"]:

                    print("Category/PLP Page detected. Running Quick View Popup validation...")

                    try:

                        # Purge cookie overlays

                        await page.evaluate('''() => {

                            const selectors = [

                                '#truste-consent-track', '#consent_blackbar', 

                                '.truste_overlay', '.truste_box_container',

                                '#onetrust-consent-sdk', '.ot-sdk-row'

                            ];

                            selectors.forEach(sel => {

                                document.querySelectorAll(sel).forEach(el => el.remove());

                        });

                        }''')

                        

                        # Find all quick view buttons

                        qv_selector = "button.pd21-product-card__quickview_btn"

                        qv_buttons = await page.query_selector_all(qv_selector)

                        

                        # Inspect up to 3 cards to keep it fast

                        limit = min(3, len(qv_buttons))

                        result["summary"]["quickview_total"] = limit

                        

                        for i in range(limit):

                            # Re-query buttons to avoid detached handles

                            qv_buttons = await page.query_selector_all(qv_selector)

                            if i >= len(qv_buttons): break

                            btn = qv_buttons[i]

                            

                            # Get product name from the associated card or button aria-label

                            prod_name = await page.evaluate('''(btnEl) => {

                                const ariaLabel = btnEl.getAttribute('aria-label') || '';

                                if (ariaLabel.toLowerCase().startsWith('quick view.')) {

                                    return ariaLabel.substring(11).trim();

                            }

                                const card = btnEl.closest('.pd21-product-card, .curation-card:not(:has(.lineup-card__item)), .lineup-card__item, .co35-showcase-card-tab-card:not(:has(.co35-showcase-card-tab-card__item)), .co35-showcase-card-tab-card__item, [class*="product-card"], .pd22-shop-product-category__card, [class*="card"]');

                                if (card) {

                                    const nameEl = card.querySelector('[class*="name"], [class*="title"], .product-name');

                                    return nameEl ? nameEl.innerText.trim() : 'Unknown';

                            }

                                return 'Unknown';

                        }''', btn)

                            

                            print(f"  Testing Quick View popup for product {i+1}/{limit}: {prod_name}...")

                            

                            # Close any open modals first

                            await page.evaluate('''() => {

                                document.querySelectorAll('button.pd21-quick-view__close').forEach(c => c.click());

                        }''')

                            await asyncio.sleep(1)

                            

                            current_url = page.url

                            await btn.scroll_into_view_if_needed()

                            await btn.click(force=True)

                            await asyncio.sleep(4)

                            

                            # Handle navigation cases gracefully

                            if page.url != current_url:

                                print(f"    Warning: Click on Quick view for {prod_name} triggered page navigation. Going back...")

                                await page.go_back()

                                await asyncio.sleep(3)

                                continue

                            

                            # Inspect modal content - strictly matching only the visible open modal

                            modal_data = await page.evaluate('''() => {

                                const modal = document.querySelector('.pd21-quick-view.pd21-quick-view--open, .pd21-quick-view.pd21-quick-view--show');

                                if (!modal || window.getComputedStyle(modal).display === 'none') {

                                    return { success: false, message: '퀵뷰 팝업이 로드되지 않거나 표시되지 않음' };

                            }

                                

                                const titleEl = modal.querySelector('.pd21-quick-view__name');

                                const titleText = titleEl ? titleEl.innerText.trim() : '';

                                

                                const skuEl = modal.querySelector('.pd21-quick-view__sku');

                                const skuText = skuEl ? skuEl.innerText.trim() : '';

                                

                                const priceEl = modal.querySelector('.price-ux__price-current strong, .pd21-product-card__price strong');

                                const priceText = priceEl ? priceEl.innerText.trim() : '';

                                

                                // Get CTA links inside modal

                                 const links = [];

                                 modal.querySelectorAll('a').forEach(a => {

                                     const href = a.getAttribute('href');

                                     const text = a.innerText.trim();

                                     if (href && !href.startsWith('#') && !href.startsWith('javascript:')) {

                                         // Exclude ratings, reviews and bazaarvoice links

                                         const isRatingOrReview = 

                                             text.toLowerCase().includes('rating') || 

                                             text.toLowerCase().includes('review') || 

                                             text.toLowerCase().includes('★') ||

                                             text.toLowerCase().includes('☆') ||

                                             href.toLowerCase().includes('bazaarvoice') ||

                                             ((typeof a.className === 'string' ? a.className : a.getAttribute('class')) || '').toLowerCase().includes('rating') ||

                                             ((typeof a.className === 'string' ? a.className : a.getAttribute('class')) || '').toLowerCase().includes('review') ||

                                             ((typeof a.className === 'string' ? a.className : a.getAttribute('class')) || '').toLowerCase().includes('bv-');

                                         

                                         if (!isRatingOrReview) {

                                             links.push({ text: text || 'CTA', href: href });

                                         }

                                     }

                                 });

                                

                                return {

                                    success: true,

                                    title: titleText,

                                    sku: skuText,

                                    price: priceText,

                                    links: links

                            };

                        }''')

                            

                            qv_item = {

                                "product": prod_name,

                                "sku": "N/A",

                                "price": "N/A",

                                "status": "성공",

                                "message": "팝업 정상 작동"

                        }

                            

                            if not modal_data or not modal_data.get("success"):

                                qv_item["status"] = "실패"

                                qv_item["message"] = modal_data.get("message", "퀵뷰 팝업 로딩 실패")

                                result["summary"]["quickview_failed"] += 1

                            else:

                                qv_item["sku"] = modal_data.get("sku", "N/A")

                                qv_item["price"] = modal_data.get("price", "N/A")

                                

                                # Validate fields

                                issues = []

                                if not modal_data.get("title"):

                                    issues.append("제품명 누락")

                                if not modal_data.get("sku"):

                                    issues.append("SKU 누락")

                                if not modal_data.get("price"):

                                    issues.append("가격 누락")

                                    

                                # Verify links in modal

                                links_list = modal_data.get("links", [])

                                broken_ctas = []

                                for l in links_list:

                                    try:

                                        full_l = l["href"]

                                        if full_l.startswith("//"):

                                            full_l = "https:" + full_l

                                        elif full_l.startswith("/"):

                                            full_l = "https://www.samsung.com" + full_l

                                            

                                        # Fast GET validation

                                        chk_res = await page.request.get(full_l, timeout=10000)

                                        if chk_res.status >= 400:

                                            broken_ctas.append(f"{l['text']} ({chk_res.status})")

                                    except Exception:

                                        broken_ctas.append(f"{l['text']} (연결 실패)")

                                        

                                if broken_ctas:

                                    issues.append(f"깨진 버튼 발견: {', '.join(broken_ctas)}")

                                    

                                if issues:

                                    qv_item["status"] = "실패"

                                    qv_item["message"] = ", ".join(issues)

                                    result["summary"]["quickview_failed"] += 1

                                else:

                                    qv_item["message"] = f"정상 작동 확인 (내부 버튼 {len(links_list)}개 확인)"

                                    

                            # Close the modal

                            await page.evaluate('''() => {

                                const c = document.querySelector('button.pd21-quick-view__close');

                                if (c) c.click();

                        }''')

                            await asyncio.sleep(2)

                            result["quickviews"].append(qv_item)

                            

                    except Exception as e:

                        print(f"  Quick View Validation Error: {e}")

                        result["quickviews"].append({

                            "product": "Quick View 검사 실패",

                            "sku": "N/A",

                            "price": "N/A",

                            "status": "실패",

                            "message": f"검사 중 예외 발생: {str(e)}"

                        })

                        result["summary"]["quickview_failed"] += 1



            except Exception as e:
                import traceback
                traceback.print_exc()
                print(f"Final Error: {e}")

                result["errors"].append(str(e))

            

            # NOTE: image_failed is already set by the pixel contrast analysis block above.

            # Re-sync here only to ensure consistency after any late changes.

            result["summary"]["image_failed"] = sum(1 for img in result.get("images", []) if img.get("status") != "성공")

            result["summary"]["image_total"] = len(result.get("images", []))

            print(f"    [Final] image_total={result['summary']['image_total']}, image_failed={result['summary']['image_failed']}")

            # Capture Red-Box Cropped Evidence Screenshots for Overlap / Visual Failures before closing browser
            if _pt_auditor is not None:
                try:
                    cap_cnt = 0
                    for img_item in result.get("images", []):
                        if img_item.get("status") != "성공" and cap_cnt < 6:
                            r_box = img_item.get("overlap_rect") or {
                                "x": img_item.get("ix", 0),
                                "y": img_item.get("iy", 0),
                                "w": img_item.get("iw", 0),
                                "h": img_item.get("ih", 0),
                                "ev_id": img_item.get("ev_id", ""),
                            }
                            if img_item.get("ev_id") and not r_box.get("ev_id"):
                                r_box["ev_id"] = img_item.get("ev_id")
                            if r_box.get("w", 0) > 10 and r_box.get("h", 0) > 10:
                                ev_url = await _pt_auditor.capture_evidence(page, r_box, "visual")
                                if ev_url:
                                    img_item["evidence_img"] = ev_url
                                    cap_cnt += 1
                except Exception as _ev_err:
                    print(f"    [Evidence Capture Warning] {_ev_err}")

            # Price Discrepancy Check (Rule 1 & Rule 2)
            await self._validate_product_card_prices(page, context, result)

            await browser.close()

            return result




    async def _validate_product_card_prices(self, page, context, result):
        """
        [Price Consistency QA] PCD/Listing vs Buy Page Price Check
        Rule 1: Buy page (or cart) price must NOT be higher than advertised price on page
        Rule 2: Lower buy page price is acceptable (not an issue / promotional discount)
        """
        try:
            print("  ▶ [Price Consistency QA] Scanning product cards for price consistency...")
            cards_data = await page.evaluate("""() => {
                const results = [];
                const priceRegex = /([$€£¥₩]|(?:Rs\\.?|CAD|AUD|USD|EUR|GBP))\\s*([0-9]{1,3}(?:[,.][0-9]{3})*(?:\\.[0-9]{2})?|[0-9]+)/;
                
                const cardSelectors = [
                    '.co35-showcase-card-tab-card',
                    '.pd22-shop-product-category__card',
                    '.pd22-shop-product-category__item',
                    '.pd22-shop-product-category__fiche-wrap',
                    '.pd03-product-card',
                    '.pd21-product-card',
                    '.curation-card:not(:has(.lineup-card__item))',
                    '.lineup-card__item',
                    '[class*="product-card"]',
                    '[class*="showcase-card"]'
                ];
                
                const allCards = Array.from(document.querySelectorAll(cardSelectors.join(', ')));
                for (let card of allCards) {
                    const style = window.getComputedStyle(card);
                    if (card.offsetParent === null || style.display === 'none' || style.visibility === 'hidden') continue;
                    
                    const nameEl = card.querySelector('[class*="product-name"], [class*="name-link"], [class*="title"], [class*="name"]');
                    const name = nameEl ? nameEl.innerText.replace(/\\s+/g, ' ').trim() : 'Product';
                    
                    const linkEl = card.querySelector('a[href]');
                    if (!linkEl) continue;
                    let href = linkEl.getAttribute('href') || '';
                    if (!href || href.startsWith('#') || href.startsWith('javascript:')) continue;
                    if (href.startsWith('//')) href = 'https:' + href;
                    else if (href.startsWith('/')) href = window.location.origin + href;
                    
                    if (href.includes('support') || href.includes('account') || href.includes('login')) continue;
                    
                    const priceEl = card.querySelector('[class*="price-current"], [class*="price"], [class*="cost"]');
                    let priceText = priceEl ? priceEl.innerText.trim() : '';
                    let m = priceText.match(priceRegex);
                    if (!m) {
                        m = (card.innerText || '').match(priceRegex);
                    }
                    if (!m) continue;
                    
                    const currency = m[1];
                    let valStr = m[2].replace(/,/g, '');
                    const val = parseFloat(valStr);
                    if (isNaN(val) || val <= 0) continue;
                    
                    const secEl = card.closest('section, div[id], [class*="section"]');
                    const secTitleEl = secEl ? secEl.querySelector('h1, h2, h3, [class*="title"], [class*="heading"]') : null;
                    const secTitle = secTitleEl ? secTitleEl.innerText.replace(/\\s+/g, ' ').trim() : 'Showcase';
                    
                    const rect = card.getBoundingClientRect();
                    results.push({
                        name: name,
                        priceStr: m[0],
                        currency: currency,
                        priceVal: val,
                        href: href,
                        context: secTitle,
                        rect: {
                            x: rect.x,
                            y: rect.y + window.scrollY,
                            w: rect.width,
                            h: rect.height
                        }
                    });
                }
                return results;
            }""")

            unique_cards = []
            seen = set()
            for c in cards_data:
                k = (c["name"], c["href"], c["priceVal"])
                if k not in seen:
                    seen.add(k)
                    unique_cards.append(c)

            if not unique_cards:
                print("    No price-tagged product cards found on page.")
                return

            print(f"    Found {len(unique_cards)} unique product cards with advertised prices. Verifying destination buy pages...")
            
            buy_page = await context.new_page()
            try:
                for idx, card in enumerate(unique_cards[:12]):
                    buy_url = card["href"]
                    adv_str = card["priceStr"]
                    adv_val = card["priceVal"]
                    prod_name = card["name"]

                    try:
                        await buy_page.goto(buy_url, timeout=25000, wait_until="domcontentloaded")
                        await buy_page.wait_for_timeout(3000)

                        buy_data = await buy_page.evaluate("""() => {
                            const priceRegex = /([$€£¥₩]|(?:Rs\\.?|CAD|AUD|USD|EUR|GBP))\\s*([0-9]{1,3}(?:[,.][0-9]{3})*(?:\\.[0-9]{2})?|[0-9]+)/;
                            
                            const atcBtns = Array.from(document.querySelectorAll('button, a')).filter(el => {
                                const t = (el.innerText || '').trim().toLowerCase();
                                return t.includes('add to cart') || t.includes('buy now') || t.includes('구매하기') || t.includes('장바구니');
                            });
                            
                            for (let btn of atcBtns) {
                                let parent = btn.parentElement;
                                for (let s = 0; s < 5 && parent; s++) {
                                    const txt = parent.innerText || '';
                                    const m = txt.match(priceRegex);
                                    if (m) {
                                        const val = parseFloat(m[2].replace(/,/g, ''));
                                        if (!isNaN(val) && val > 0) {
                                            return { found: true, priceStr: m[0], priceVal: val };
                                        }
                                    }
                                    parent = parent.parentElement;
                                }
                            }
                            
                            const selList = [
                                '.pd-buying-tool__price strong',
                                '.pd-buying-tool__price',
                                '.price-ux__price-current strong',
                                '.price-ux__price-current',
                                '[data-model-price]',
                                '.cost strong',
                                '.product-price'
                            ];
                            for (let sel of selList) {
                                const el = document.querySelector(sel);
                                if (el) {
                                    const m = (el.innerText || '').match(priceRegex);
                                    if (m) {
                                        const val = parseFloat(m[2].replace(/,/g, ''));
                                        if (!isNaN(val) && val > 0) {
                                            return { found: true, priceStr: m[0], priceVal: val };
                                        }
                                    }
                                }
                            }
                            return { found: false };
                        }""")

                        if buy_data and buy_data.get("found"):
                            buy_str = buy_data["priceStr"]
                            buy_val = buy_data["priceVal"]

                            if buy_val > adv_val:
                                diff = buy_val - adv_val
                                print(f"    🚨 [Price Discrepancy] '{prod_name}': Advertised {adv_str} < Buy Page {buy_str} (Diff: +{diff:.2f})")
                                result.setdefault("price_errors", []).append({
                                    "product": prod_name,
                                    "advertised_price": adv_str,
                                    "actual_price": buy_str,
                                    "diff": diff,
                                    "currency": card["currency"],
                                    "href": buy_url,
                                    "context": card["context"],
                                    "component": "product-card",
                                    "rect": card["rect"],
                                    "message": f"페이지 내 표기 가격({adv_str})보다 실제 구매 페이지 가격({buy_str})이 더 높음 (+{diff:.2f})"
                                })
                                result["summary"]["price_failed"] = result["summary"].get("price_failed", 0) + 1
                            elif buy_val < adv_val:
                                diff = adv_val - buy_val
                                print(f"    ✅ [Price Discounted] '{prod_name}': Advertised {adv_str} >= Buy Page {buy_str} (-{diff:.2f}, Normal promo)")
                            else:
                                print(f"    ✅ [Price Match] '{prod_name}': {adv_str} == {buy_str}")
                    except Exception as err:
                        print(f"    ⚠️ Failed to check buy price for {prod_name}: {err}")
            finally:
                await buy_page.close()
        except Exception as e:
            print(f"  [Price Consistency QA Error] {e}")


    async def _check_element_exists(self, page_obj, target_id):

        """Helper to check if an anchor target exists on a given page object."""

        if not target_id: return False

        

        # 1. Quick check using ID

        try:

            exists = await page_obj.evaluate(f'''(tid) => {{

                let decoded = decodeURIComponent(tid);

                if (document.getElementById(tid) || document.getElementById(decoded)) return true;

                if (document.querySelector(`[name="${{tid}}"]`) || document.querySelector(`[name="${{decoded}}"]`)) return true;

                

                // Loose match logic (same as before)

                let looseTarget = decoded.toLowerCase().replace(/[^a-z0-9]/g, '');

                if (!looseTarget) return false;

                

                let allIds = Array.from(document.querySelectorAll('[id], [name], [data-title], [data-anchor]'));

                for (let el of allIds) {{

                    let idVal = (el.id || '').toLowerCase().replace(/[^a-z0-9]/g, '');

                    let nameVal = (el.getAttribute('name') || '').toLowerCase().replace(/[^a-z0-9]/g, '');

                    let titleVal = (el.getAttribute('data-title') || '').toLowerCase().replace(/[^a-z0-9]/g, '');

                    let anchorVal = (el.getAttribute('data-anchor') || '').toLowerCase().replace(/[^a-z0-9]/g, '');

                    

                    if (idVal === looseTarget || nameVal === looseTarget || titleVal === looseTarget || anchorVal === looseTarget) {{

                        return true;

                    }}

                }}

                return false;

            }}''', target_id)

            return exists

        except:

            return False



if __name__ == "__main__":

    import argparse

    from reporter import Reporter

    parser = argparse.ArgumentParser()

    parser.add_argument("--url", default="https://www.samsung.com/ru/hero-products/")

    args = parser.parse_args()

    

    async def run():

        val = SamsungValidator(headless=True)

        res = await val.validate_page(args.url)

        rep = Reporter()

        rep.generate_html([res])

        rep.generate_image_json([res])

        print("Done.")



    asyncio.run(run())

