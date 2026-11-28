#!/usr/bin/env python3
"""提审预审扫描：只读，启发式，输出 Markdown。用法: python3 scan.py <项目根目录>"""
import os
import plistlib
import re
import sys

SKIP_DIRS = {
    ".git", "node_modules", "Pods", "build", ".dart_tool", ".gradle", "DerivedData",
    ".idea", ".vscode", "dist", ".next", "vendor", "Carthage", ".symlinks", ".pub-cache", "server", "backend",
}
CODE_EXT = {".swift", ".m", ".mm", ".h", ".kt", ".java", ".dart", ".js", ".jsx", ".ts", ".tsx", ".vue"}
MAX_FILE = 1_000_000
COMMENT = re.compile(r"^\s*(//|#|\*|/\*|<!--)")

findings = []


def add(level, market, title, rule, evidence, fix):
    findings.append(dict(level=level, market=market, title=title, rule=rule, evidence=evidence, fix=fix))


TEST_DIRS = {"test", "tests", "Tests", "integration_test", "androidTest", "__tests__", "e2e", "UITests", "RunnerTests", "tools", "scripts"}
NATIVE_IOS_EXT = (".swift", ".m", ".mm")


def walk(root):
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS and x not in TEST_DIRS and not x.startswith(".")]
        for f in files:
            yield os.path.join(d, f)


def read(path):
    try:
        if os.path.getsize(path) > MAX_FILE:
            return ""
        with open(path, encoding="utf-8", errors="ignore") as fh:
            return fh.read()
    except OSError:
        return ""


def grep(texts, pattern, flags=0, limit=3):
    rx = re.compile(pattern, flags | re.M)
    hits = []
    for path, text in texts.items():
        for i, line in enumerate(text.splitlines(), 1):
            if COMMENT.match(line):
                continue
            if rx.search(line):
                hits.append(f"{path}:{i}")
                if len(hits) >= limit:
                    return hits
    return hits


def rel(root, p):
    return os.path.relpath(p, root)


# Apple required-reason API categories → indicative symbols
REQUIRED_REASON = {
    "NSPrivacyAccessedAPICategoryUserDefaults": r"\bUserDefaults\b|NSUserDefaults|shared_preferences|AsyncStorage|SharedPreferences",
    "NSPrivacyAccessedAPICategoryFileTimestamp": r"creationDate|modificationDate|NSFileCreationDate|NSFileModificationDate|\b[fl]?stat\(\s*[^\")]*,\s*&|getattrlist",
    "NSPrivacyAccessedAPICategorySystemBootTime": r"systemUptime|mach_absolute_time",
    "NSPrivacyAccessedAPICategoryDiskSpace": r"volumeAvailableCapacity|NSFileSystemFreeSize|statfs|systemFreeSize",
    "NSPrivacyAccessedAPICategoryActiveKeyboards": r"activeInputModes",
}

# SDKs that must not start before privacy consent on Chinese Android stores
CN_SDK_INIT = {
    "友盟": r"UMConfigure\.init|UMConfigure\.preInit|umeng",
    "极光推送": r"JPushInterface\.init|JCollectionAuth|jpush",
    "个推": r"PushManager\.getInstance\(\)\.initialize|com\.igexin|getuiflut",
    "腾讯 Bugly": r"CrashReport\.initCrashReport|Bugly\.init",
    "高德地图": r"AMapLocationClient|MapsInitializer",
    "百度地图": r"SDKInitializer\.initialize|LocationClient\(",
    "Firebase": r"FirebaseApp\.initializeApp|Firebase\.initializeApp",
    "Sentry": r"SentryAndroid\.init|SentryFlutter\.init|Sentry\.init",
    "Google 广告": r"MobileAds\.initialize|MobileAds\.instance\.initialize",
    "穿山甲/优量汇": r"TTAdSdk\.init|GDTAdSdk\.init",
    "神策/GrowingIO": r"SensorsDataAPI\.startWithConfigOptions|GrowingIO\.startWithConfiguration",
}
CN_DEVICE_ID = r"getSimCountryIso|simCountryIso|getNetworkOperator|getDeviceId\(|getImei\(|getMeid\(|getSubscriberId\(|getSimSerialNumber\(|Settings\.Secure\.ANDROID_ID|getMacAddress\(|Build\.getSerial\(|getInstalledPackages\(|getInstalledApplications\(|getPrimaryClip\(|getSensorList\("
SENSITIVE_PERMS = {
    "android.permission.QUERY_ALL_PACKAGES": "读取已安装应用列表，国内市场和 Google Play 都严格限制",
    "android.permission.REQUEST_INSTALL_PACKAGES": "安装未知来源应用，需有明确的自更新或下载功能",
    "android.permission.READ_PHONE_STATE": "读取设备标识，多数 App 不需要",
    "android.permission.ACCESS_BACKGROUND_LOCATION": "后台定位，需强理由",
    "android.permission.SYSTEM_ALERT_WINDOW": "悬浮窗",
    "android.permission.READ_SMS": "读短信",
    "android.permission.READ_CALL_LOG": "读通话记录",
    "android.permission.READ_CONTACTS": "读通讯录",
    "android.permission.GET_ACCOUNTS": "读取账户列表",
    "android.permission.MANAGE_EXTERNAL_STORAGE": "所有文件访问",
    "android.permission.READ_MEDIA_IMAGES": "读取全部照片；只选一张图应改用系统照片选择器（Google Play 已限制）",
    "android.permission.READ_MEDIA_VIDEO": "读取全部视频；只选单个视频应改用系统照片选择器",
}
USAGE_KEYS_BY_SYMBOL = {
    "NSCameraUsageDescription": r"AVCaptureDevice|AVCaptureSession|UIImagePickerController|VNDocumentCamera|image_picker|expo-camera|vision-camera|^\s*camera:",
    "NSPhotoLibraryUsageDescription": r"PHPhotoLibrary|PHPickerViewController|image_picker|photo_manager",
    "NSMicrophoneUsageDescription": r"AVAudioRecorder|AVAudioSession.*record|record\b.*audio|speech_to_text|flutter_sound",
    "NSLocationWhenInUseUsageDescription": r"CLLocationManager|geolocator|expo-location|requestWhenInUseAuthorization",
    "NSContactsUsageDescription": r"CNContactStore|flutter_contacts|contacts_service",
    "NSSpeechRecognitionUsageDescription": r"SFSpeechRecognizer|speech_to_text",
    "NSUserTrackingUsageDescription": r"ATTrackingManager|advertisingIdentifier|app_tracking_transparency",
}
VAGUE_USAGE = re.compile(r"^(需要|请求|访问|允许|allow|need|requires?)[^，,。.]{0,8}$|^\$\(|^$", re.I)


def main(root):
    root = os.path.abspath(root)
    texts, plists, manifests, xcprivacy = {}, [], [], []
    for p in walk(root):
        name = os.path.basename(p)
        ext = os.path.splitext(p)[1]
        if name == "Info.plist":
            plists.append(p)
        elif name == "AndroidManifest.xml":
            manifests.append(p)
        elif name == "PrivacyInfo.xcprivacy":
            xcprivacy.append(p)
        if name in ("Generated.xcconfig", "flutter_export_environment.sh") or "/ephemeral/" in p or name.startswith("GeneratedPluginRegistrant") or re.search(r"\.(g|freezed|gr|mocks)\.dart$|\.min\.js$", name):
            continue
        if name.endswith(".d.ts") or re.search(r"\.(module|bundle|vendor)\.js$", name) or "/vendor/" in rel(root, p) or rel(root, p).startswith(("third_party/", "vendor/")):
            continue
        if re.search(r"(_test|\.test|\.spec|Tests?)\.(dart|js|ts|tsx|swift|kt|java)$", name):
            continue
        if ext in CODE_EXT or name in ("Podfile", "pubspec.yaml", "package.json", "build.gradle", "build.gradle.kts", "app.json", "app.config.js", "app.config.ts", "eas.json"):
            t = read(p)
            if t:
                texts[rel(root, p)] = t

    expo = load_expo(root)
    has_ios = bool(plists) or any(k.endswith((".swift", ".m")) for k in texts) or bool(expo.get("ios"))
    has_android = bool(manifests) or bool(expo.get("android"))
    app_plists = [p for p in plists if "Tests" not in p and "Extension" not in p and "Activity" not in p] or plists

    if has_ios:
        scan_ios(root, texts, app_plists, xcprivacy, expo)
    if has_android:
        scan_android(root, texts, manifests, expo)
    scan_common(texts, has_ios, has_android)
    report(root, has_ios, has_android, len(texts))


def load_expo(root):
    import json
    p = os.path.join(root, "app.json")
    try:
        with open(p, encoding="utf-8") as fh:
            data = json.load(fh)
        return data.get("expo", data) if isinstance(data, dict) else {}
    except Exception:
        return {}


def pods_with_manifest(root):
    found = []
    for base in ("ios/Pods", "Pods", "ios/.symlinks"):
        d = os.path.join(root, base)
        if not os.path.isdir(d):
            continue
        for dirpath, _, files in os.walk(d, followlinks=True):
            if "PrivacyInfo.xcprivacy" in files:
                found.append(dirpath)
            if len(found) > 50:
                return found
    return found


def scan_ios(root, texts, plists, xcprivacy, expo):
    declared = set()
    for item in (expo.get("ios", {}).get("privacyManifests", {}) or {}).get("NSPrivacyAccessedAPITypes", []):
        declared.add(item.get("NSPrivacyAccessedAPIType"))
    for p in xcprivacy:
        try:
            with open(p, "rb") as fh:
                data = plistlib.load(fh)
            for item in data.get("NSPrivacyAccessedAPITypes", []):
                declared.add(item.get("NSPrivacyAccessedAPIType"))
        except Exception:
            pass
    native = {k: v for k, v in texts.items() if k.endswith(NATIVE_IOS_EXT)}
    for cat, pat in REQUIRED_REASON.items():
        hits = grep(native, pat)
        if hits and cat not in declared:
            add("阻断", "iOS", f"疑似使用需要理由的 API，但 Privacy Manifest 未声明 `{cat}`", "Privacy Manifest / ITMS-91053",
                hits, "在 App 的 PrivacyInfo.xcprivacy 的 NSPrivacyAccessedAPITypes 中加入该类别和理由代码；确认相关第三方 SDK 版本已自带 manifest")
    cross = grep(texts, r"shared_preferences|AsyncStorage|react-native-mmkv|firebase_core|google_mobile_ads|@react-native-firebase", re.I)
    pod_manifests = pods_with_manifest(root)
    if not xcprivacy and not expo.get("ios", {}).get("privacyManifests") and cross and not pod_manifests:
        add("阻断", "iOS", "使用了需要隐私清单的插件/SDK，但工程和依赖里都没找到 PrivacyInfo.xcprivacy", "Privacy Manifest / ITMS-91053", cross,
            "在 ios/Runner（或主 target）加 PrivacyInfo.xcprivacy，写明收集的数据类型和需要理由的 API；同时把插件升级到自带清单的版本。若尚未 pod install，先安装依赖再复查")
    elif not xcprivacy and not expo.get("ios", {}).get("privacyManifests") and cross:
        add("建议", "iOS", f"主工程没有 PrivacyInfo.xcprivacy（依赖里已有 {len(pod_manifests)} 份自带清单）", "Privacy Manifest", cross,
            "App 自身原生代码没用到需要理由的 API 时不会被拦；仍建议补一份 App 级清单写明收集的数据类型，并与 App Store Connect 隐私标签对齐")
    elif not xcprivacy and not expo.get("ios", {}).get("privacyManifests") and not cross:
        add("建议", "iOS", "主工程没有 PrivacyInfo.xcprivacy", "Privacy Manifest", [],
            "App 自身代码用到需要理由的 API 时必须添加；同时核对 App Store Connect 隐私标签与所用 SDK 一致。第三方 SDK 需各自带 manifest（升级到较新版本通常已自带）")

    info = dict(expo.get("ios", {}).get("infoPlist", {}) or {})
    strings = {}
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS and not x.startswith(".")]
        if dirpath.endswith(".lproj") and "InfoPlist.strings" in files:
            for mt in re.finditer(r'"?(NS\w+UsageDescription)"?\s*=\s*"([^"]*)"', read(os.path.join(dirpath, "InfoPlist.strings"))):
                strings.setdefault(mt.group(1), []).append((rel(root, os.path.join(dirpath, "InfoPlist.strings")), mt.group(2)))
    for p in plists:
        try:
            with open(p, "rb") as fh:
                info.update(plistlib.load(fh))
        except Exception:
            continue
    plugin_opts = " ".join(str(x) for x in expo.get("plugins", []) if isinstance(x, list))
    for key, pat in USAGE_KEYS_BY_SYMBOL.items():
        hits = grep(texts, pat, re.I)
        if key == "NSCameraUsageDescription" and "cameraPermission" in plugin_opts:
            continue
        if hits and key not in info:
            add("阻断", "iOS", f"代码疑似使用相关能力，Info.plist 缺 `{key}`", "5.1.1", hits, "补充用途说明，写清用于什么功能")
    for key, val in info.items():
        if key.startswith("NS") and key.endswith("UsageDescription") and isinstance(val, str) and VAGUE_USAGE.search(val.strip()):
            add("高风险", "iOS", f"`{key}` 用途说明过于笼统或为空：「{val}」", "5.1.1(i)", [], "改成具体用途，如「用于拍摄并上传头像」")
    overridden = sorted({key for key, items in strings.items()
                         for path, val in items if isinstance(info.get(key), str) and val.strip() != info[key].strip()})
    if overridden:
        paths = sorted({path for key in overridden for path, _ in strings[key]})
        add("建议", "iOS", f"{len(overridden)} 项权限用途说明被 InfoPlist.strings 覆盖，与 Info.plist 写法不同：{'、'.join(k.replace('UsageDescription', '') for k in overridden)}", "5.1.1(ii)", paths[:3],
            "审核员看到的是本地化后的文案。逐条核对各语言文案都和实际行为一致")
    always = [k for k in ("NSLocationAlwaysAndWhenInUseUsageDescription", "NSLocationAlwaysUsageDescription") if k in info]
    if always and not grep(texts, r"requestAlwaysAuthorization|LocationPermission\.always|Permission\.locationAlways|requestBackgroundPermissions", re.I) and "location" not in (info.get("UIBackgroundModes") or []):
        add("建议", "iOS", f"声明了 {'、'.join(always)}，但代码里没有申请「始终」定位", "5.1.1 数据最小化", [], "删除多余的 Always 定位用途说明")

    ads = grep(texts, AD_SDKS, re.I)
    if ads and not grep(texts, r"ATTrackingManager|app_tracking_transparency|expo-tracking-transparency|requestTrackingPermissions"):
        add("高风险", "iOS", "接入了广告/归因 SDK 或读取 IDFA，但未发现 ATT 授权请求", "5.1.2", ads,
            "接入 ATT 授权弹窗并在 Info.plist 写 NSUserTrackingUsageDescription；不追踪的话关掉 SDK 的 IDFA 采集")

    if info.get("NSAppTransportSecurity", {}).get("NSAllowsArbitraryLoads") is True:
        add("高风险", "iOS", "ATS 全局放开（NSAllowsArbitraryLoads = true）", "1.6 / 2.5", [],
            "改成只对必要域名加例外，并在审核备注说明原因")
    modes = info.get("UIBackgroundModes") or []
    if "location" in modes:
        add("高风险", "iOS", "声明了后台定位（UIBackgroundModes 含 location）", "2.5.4 / 5.1.5", [],
            "确认后台定位是核心功能并在用途说明里写清；否则去掉后台模式，只在前台定位")
    for key in ("NSLocationAlwaysAndWhenInUseUsageDescription", "NSLocationAlwaysUsageDescription"):
        val = info.get(key)
        if isinstance(val, str) and len(val.strip()) < 30:
            add("高风险", "iOS", f"`{key}` 说明太短：「{val}」", "5.1.1(ii) / 5.1.5", [], "写清后台定位用来做什么、对用户有什么好处")

    for hit in grep(texts, r"sk_live_[A-Za-z0-9_]{8,}|sk_test_[A-Za-z0-9_]{8,}|AKIA[0-9A-Z]{16}|-----BEGIN (RSA |EC )?PRIVATE KEY", 0, 3):
        add("阻断", "iOS/安卓", "客户端代码里有服务端密钥", "1.6 数据安全", [hit], "立刻作废该密钥并移到服务端，客户端只放公开的 publishable key")
    stg = grep(texts, r"https?://(staging|stg|dev|test)[-.][\w.-]+|https?://(localhost|127\.0\.0\.1|10\.0\.2\.2)", re.I)
    if stg:
        add("高风险", "iOS/安卓", "发布代码里有测试/预发环境地址", "2.1 完整性", stg, "确认发布构建指向生产环境；测试地址只放在 debug 配置里")

    third = grep(texts, r"WXApi|wechat|fluwx|GoogleSignIn|google_sign_in|providers/google|FBSDKLogin|facebook_auth|flutter_facebook_auth|TencentOpenAPI|WeiboSDK|signInWithOAuth", re.I)
    apple = grep(texts, r"ASAuthorizationAppleIDProvider|sign_in_with_apple|AppleAuthentication|SignInWithApple", re.I)
    if third and not apple:
        add("高风险", "iOS", "发现第三方登录，未发现 Sign in with Apple 或其他同等登录选项", "4.8", third,
            "若第三方登录用于建立主账号，增加 Sign in with Apple（或符合 4.8 的同等选项）；仅分享用途可忽略")

    siwa = grep(texts, r"sign_in_with_apple|SignInWithApple\.getAppleIDCredential|ASAuthorizationAppleIDProvider|expo-apple-authentication", re.I)
    if siwa and not grep(texts, r"authorizationCode", 0):
        add("高风险", "iOS", "使用 Sign in with Apple，但代码里没有取 authorizationCode，注销时可能无法撤销 Apple 授权", "5.1.1(v)", siwa,
            "登录时把 authorizationCode 交给后端换取 refresh token；删除账号时后端调用 Apple 的 revoke 接口")

    bundles = set()
    for dirpath, dirs, files in os.walk(os.path.join(root, "ios")):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        for f in files:
            if f.endswith(".xcconfig") and not re.search(r"dev|debug|staging|beta|test|Generated", f, re.I):
                for mt in re.finditer(r"PRODUCT_BUNDLE_IDENTIFIER\s*=\s*(\S+)", read(os.path.join(dirpath, f))):
                    if not re.search(r"\.(dev|beta|staging|test)$", mt.group(1)):
                        bundles.add(mt.group(1))
    if len(bundles) > 1:
        add("高风险", "iOS", f"同一代码库出多个正式 Bundle ID：{'、'.join(sorted(bundles))}", "4.3(a) Spam", [],
            "确认各 App 的销售地区完全不重叠，并在审核备注说明拆分原因（如按地区合规）和各自差异")

    ext_pay = grep(texts, r"alipay|AlipaySDK|tobias|WXPay|PayReq|wechat_pay|flutter_stripe|@stripe/stripe-react-native|StripePaymentSheet|PaymentSheet|presentPaymentSheet", re.I)
    virtual = grep(texts, r"coins?\b|gems?\b|金币|钻石|会员|vip|premium|credits?\b", re.I)
    iap = grep(texts, r"StoreKit|SKPaymentQueue|Product\.purchase|in_app_purchase|purchases_flutter|RevenueCat|react-native-purchases|react-native-iap|expo-in-app-purchases", re.I)
    split = iap and grep(texts, r"Platform\.isIOS|Platform\.isAndroid|Platform\.OS\s*===?\s*['\"](ios|android)|#if os\(iOS\)", 0)
    if ext_pay and split:
        add("建议", "iOS", "同时有苹果内购和第三方支付，且代码按平台分流", "3.1.1", ext_pay,
            "人工确认 iOS 构建里看不到、也调不到第三方支付入口（包括 WebView 里的支付页）")
    elif ext_pay:
        add("阻断" if virtual else "高风险", "iOS", "iOS 代码中发现第三方支付" + ("，且有虚拟币/会员等数字内容" if virtual else ""), "3.1.1", ext_pay,
            "确认只用于实物商品或线下服务；数字内容、会员、虚拟币必须走 IAP。必要时按平台在 iOS 上隐藏第三方支付入口")
    if iap and not grep(texts, r"restorePurchases|restoreCompletedTransactions|AppStore\.sync|恢复购买|Restore Purchases", re.I):
        add("高风险", "iOS", "接入了 App 内购买，但未发现恢复购买入口", "3.1.1 / 3.1.2", iap, "在付费页或设置页加「恢复购买」")
    paywall = {k: v for k, v in texts.items() if re.search(r"paywall|subscribe|订阅|purchase", k, re.I)}
    if iap and paywall and not grep(paywall, r"auto-?renew|自动续|cancel|取消订阅|Terms of Use|EULA|使用条款", re.I):
        add("高风险", "iOS", "付费页未发现订阅条款（价格、周期、自动续费、取消方式、使用条款）", "3.1.2(c)", list(paywall)[:3],
            "在购买按钮上方写清价格和周期、自动续费与取消方式，并放使用条款和隐私政策链接")


def scan_android(root, texts, manifests, expo):
    perms = {}
    for m in manifests:
        if "/build/" in m or "/test" in m.lower():
            continue
        t = read(m)
        for mt in re.finditer(r'uses-permission[^>]*android:name="([^"]+)"', t):
            perms.setdefault(mt.group(1), rel(root, m))
    for perm in expo.get("android", {}).get("permissions", []) or []:
        perms.setdefault(perm if "." in perm else "android.permission." + perm, "app.json")
    for m in manifests:
        if 'usesCleartextTraffic="true"' in read(m):
            add("高风险", "安卓", "允许明文 HTTP（usesCleartextTraffic=true）", "Google Play 数据传输安全；国内检测同样关注", [rel(root, m)],
                "关闭全局明文，用 network_security_config 只对必要域名放开")
    removed = {}
    for m in manifests:
        if "/src/main/" in m or "/build/" in m:
            continue
        flavor = m.split("/src/")[-1].split("/")[0] if "/src/" in m else "?"
        for mt in re.finditer(r'<uses-permission\s+[^>]*android:name="([^"]+)"[^>]*tools:node="remove"', read(m)):
            removed.setdefault(mt.group(1), []).append(flavor)
    for perm, why in SENSITIVE_PERMS.items():
        if perm in perms:
            note = f"；渠道包 {'、'.join(removed[perm])} 已用 tools:node=\"remove\" 移除，只核对仍保留它的渠道" if perm in removed else ""
            add("建议" if perm in removed else "高风险", "安卓", f"声明了敏感权限 `{perm.split('.')[-1]}`（{why}）{note}", "工信部个人信息保护 / 各市场权限规范",
                [perms[perm]], "确认有对应功能并在使用时申请；无对应功能就删除。还要检查第三方 SDK 合并进来的权限（build/intermediates/merged_manifests）")

    entry_pat = r"class \w+\s*(:|extends)\s*(Application|FlutterApplication|MultiDexApplication)\b|void main\(|AppRegistry\.registerComponent|createApp\("
    entries = {k: v for k, v in texts.items() if re.search(entry_pat, v)}
    consent = re.compile(r"privacy|隐私|agree|consent|同意", re.I)
    for sdk, pat in CN_SDK_INIT.items():
        hits = grep(entries, pat, re.I)
        if not hits:
            continue
        entry_text = "\n".join(entries[h.rsplit(":", 1)[0]] for h in hits)
        level = "高风险" if consent.search(entry_text) else "阻断"
        add(level, "安卓", f"{sdk} 在应用入口初始化，需确认在用户同意隐私政策之后", "个人信息保护：同意前不得收集", hits,
            "首次启动先展示隐私政策，同意后再初始化；使用该 SDK 的合规初始化接口（如友盟 preInit + init 分离）")
    if not entries or not any(grep(entries, pat, re.I) for pat in CN_SDK_INIT.values()):
        sdk_any = {sdk: grep(texts, pat, re.I, 2) for sdk, pat in CN_SDK_INIT.items() if sdk not in ("Firebase", "Sentry")}
        sdk_any = {k: v for k, v in sdk_any.items() if v}
        consent_gate = grep(texts, r"privacyAgreed|privacy_agreed|agreePrivacy|hasAgreedPrivacy|PrivacyConsent|privacyConsent|isPrivacyAccepted|同意隐私", re.I)
        if sdk_any and not consent_gate:
            ev = [h for v in sdk_any.values() for h in v][:4]
            add("阻断", "安卓", f"接入了 {'、'.join(sdk_any)}，但全项目找不到「已同意隐私政策」的判断", "个人信息保护：同意前不得收集", ev,
                "首次启动先弹隐私政策（同意/不同意），把同意结果存本地；SDK 初始化和权限申请都放在同意之后。若已有同意逻辑但命名不同，请人工核对初始化时机")
    dev = grep(texts, CN_DEVICE_ID, limit=5)
    if dev:
        add("高风险", "安卓", "读取设备标识、应用列表、剪贴板或传感器列表", "个人信息保护 / 小米史宾格等检测", dev,
            "确保仅在用户同意后、且确有必要时调用；能去掉就去掉")
    if "android.permission.ACCESS_BACKGROUND_LOCATION" in perms and not grep(texts, r"prominent|disclosure|后台定位说明|背景定位|AlertDialog[\s\S]{0,200}location", re.I):
        add("高风险", "安卓", "申请后台定位前未发现显著告知弹窗", "Google Play 位置权限政策；国内权限说明要求", [perms["android.permission.ACCESS_BACKGROUND_LOCATION"]],
            "申请前先弹出应用内说明：收集什么、为什么、后台也会收集，用户点同意后再申请")
    if not grep(texts, r"shouldShowRequestPermissionRationale|权限说明|permission_rationale|用途说明", re.I):
        add("建议", "安卓", "未发现权限用途说明弹窗", "华为/vivo 权限申请规范", [], "申请敏感权限前后同时展示用途说明浮层")

    if "android.permission.REQUEST_INSTALL_PACKAGES" in perms and grep(texts, r"installApk|\.apk['\"?]|ACTION_INSTALL_PACKAGE|application/vnd\.android\.package-archive|open_filex|OpenFilex", re.I):
        add("高风险", "安卓", "App 内下载安装包自更新", "华为/小米等应用市场：从市场安装的 App 不得绕过市场自行更新；Google Play 同样禁止", grep(texts, r"installApk|application/vnd\.android\.package-archive", re.I),
            "给应用市场单独出包：关闭自更新，并在该渠道的清单里用 tools:node=\"remove\" 移除 REQUEST_INSTALL_PACKAGES")
    for k, v in texts.items():
        if k.endswith(("build.gradle", "build.gradle.kts")) and re.search(r"targetSdk(?:Version)?\s*=?\s*flutter\.targetSdkVersion", v):
            add("建议", "安卓", "targetSdk 跟随 Flutter 默认值，脚本无法确定具体数字", "Google Play / 各市场 targetSdk 要求", [k],
                "运行 flutter --version 确认版本；Flutter 3.35 及以上默认 36。也可以在构建产物里核对")
    for k, v in texts.items():
        if k.endswith(("build.gradle", "build.gradle.kts")):
            m = re.search(r"targetSdk(?:Version)?\s*[=]?\s*(\d+)", v)
            if m and int(m.group(1)) < 36:
                add("阻断" if int(m.group(1)) < 35 else "高风险", "安卓", f"targetSdk 为 {m.group(1)}",
                    "Google Play：2026-08-31 起新应用和更新须 ≥ 36；国内各市场要求以其后台公告为准", [k],
                    "升到 36 并按 Android 16 行为变更回归测试（全面屏、返回手势等）")


AD_SDKS = r"advertisingIdentifier|ASIdentifierManager|google_mobile_ads|react-native-google-mobile-ads|GoogleMobileAds|facebook_audience_network|appsflyer|adjust_sdk|AppsFlyerLib|Adjust\.|TTAdSdk|GDTAdSdk|BUAdSDK"


def scan_common(texts, has_ios, has_android):
    account = grep(texts, r"signUp|sign_up|signup|createUser|createAccount|registerUser|/register\b|注册账号|立即注册|手机号注册", re.I)
    delete = grep(texts, r"deleteAccount|delete_account|Delete Account|注销|销户|closeAccount|account/delete|删除账号|user\.delete\(|currentUser\??\.delete\(|deleteUser|admin\.deleteUser|DELETE[\"' ]+/account", re.I)
    if account and not delete:
        add("阻断", "iOS/安卓", "发现注册流程，未发现账号删除/注销入口", "Apple 5.1.1(v)；国内市场注销要求", account, "在设置页加 App 内删除账号，说明数据处理时限")
    ugc = grep(texts, r"is_private|isPublic|publicWish|postComment|createPost|publishPost|sendComment|sendMessage|commentList|collection\(['\"]messages|发帖|发布动态|评论区|私信|chat_room|chatRoom|UserGeneratedContent", re.I)
    report_ = grep(texts, r"reportUser|reportMessage|reportContent|['\"]reports['\"]|举报|blockUser|block_user|拉黑|屏蔽", re.I)
    if ugc and not report_:
        add("高风险", "iOS/安卓", "疑似有用户生成内容，未发现举报或拉黑", "Apple 1.2；国内内容安全要求", ugc, "加举报、拉黑和内容过滤")
    webview = grep(texts, r"WKWebView|webview_flutter|react-native-webview|android\.webkit\.WebView", re.I)
    if webview and len(texts) < 40:
        add("建议", "iOS", "项目体量小且以 WebView 为主，可能被判为网页壳", "4.2", webview, "补充原生功能或离线价值")


def report(root, has_ios, has_android, n):
    order = {"阻断": 0, "高风险": 1, "建议": 2}
    findings.sort(key=lambda f: order[f["level"]])
    print(f"# 提审预审扫描结果\n\n项目：`{root}`  平台：{'iOS ' if has_ios else ''}{'安卓' if has_android else ''}  扫描代码文件：{n}\n")
    print("> 启发式扫描，会有误报和漏报。逐条打开证据确认后再采纳。业务流程、文案、截图和后台配置不在扫描范围内。\n")
    if not findings:
        print("未发现命中项。")
        return
    for lvl in ("阻断", "高风险", "建议"):
        items = [f for f in findings if f["level"] == lvl]
        if not items:
            continue
        print(f"## {lvl}（{len(items)}）\n")
        for i, f in enumerate(items, 1):
            print(f"{i}. **[{f['market']}] {f['title']}**")
            print(f"   - 规则：{f['rule']}")
            if f["evidence"]:
                print(f"   - 证据：{', '.join(f['evidence'])}")
            print(f"   - 改法：{f['fix']}")
        print()


if __name__ == "__main__":
    if len(sys.argv) != 2 or not os.path.isdir(sys.argv[1]):
        print(__doc__)
        sys.exit(2)
    main(sys.argv[1])
