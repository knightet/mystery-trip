# 안드로이드 앱 빌드

담당: C 민태홍. 명령은 모두 Windows PowerShell에서 `apps/android` 폴더를 연 상태로 적었다. macOS·Linux는 `gradlew.bat` 대신 `./gradlew`를 쓴다.

두 가지 앱이 있다.

| | 개발용 (debug) | 제출용 (release) |
|---|---|---|
| 누가 만드나 | 팀원 누구나 | 민태홍 컴퓨터에서만 (서명 키가 거기 있음) |
| 데이터 | 기본은 `packages/contracts/examples`의 예시 | 언제나 실제 서버 |
| 서명 | 컴퓨터마다 다른 디버그 키 | 팀의 릴리스 키 하나 |
| 로그 | 카카오 SDK가 **앱 키를 그대로 찍는다** | 키를 찍는 로그를 뺐다 |

## 1. 처음 한 번

1. Android Studio를 깔고 `apps/android` 폴더를 연다.
2. `local.properties.example`을 보고 필요한 이름을 `local.properties`에 넣는다. 이 파일은 커밋되지 않는다.

| 이름 | 값 |
|---|---|
| `KAKAO_NATIVE_APP_KEY` | 카카오 개발자 콘솔의 네이티브 앱 키. 비워 두면 지도 자리에 안내만 나온다 |
| `API_BASE_URL` | 서버 주소. `/api/v1/`까지, 끝에 `/`를 붙인다 |
| `USE_FAKE_API` | 개발용만. `true`면 예시, `false`면 서버 |
| `RELEASE_…` | 제출용만. 3장에서 넣는다 |

명령줄에서 자바를 못 찾으면 그 창에서 먼저 실행한다.

```powershell
$env:JAVA_HOME = "C:\Program Files\Android\Android Studio\jbr"
```

## 2. 개발용 앱

```powershell
.\gradlew.bat assembleDebug testDebugUnitTest lintDebug
```

앱은 `app\build\outputs\apk\debug\app-debug.apk`에 생긴다. Android Studio의 실행 버튼을 눌러도 된다.

**지도가 안 나올 때**

- 컴퓨터마다 디버그 키가 다르다. 5장의 방법으로 키 해시를 구해 카카오 콘솔에 추가한다.
- 보통의 에뮬레이터(x86)에는 카카오 지도 라이브러리가 없다. ARM용으로 설치하면 나온다. 처음에는 지도가 늦게 채워진다.

```powershell
& "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe" install --abi arm64-v8a -r app\build\outputs\apk\debug\app-debug.apk
```

**예시 대신 내 컴퓨터의 서버로 돌릴 때**

1. `apps/api`에서 서버를 켠다 (`uvicorn app.main:app --port 8000`).
2. `local.properties`에 `USE_FAKE_API=false`와 `API_BASE_URL=http://10.0.2.2:8000/api/v1/`를 넣고 다시 빌드한다. `10.0.2.2`는 에뮬레이터에서 본 내 컴퓨터다.
3. 실제 휴대폰은 USB로 잇고 `adb reverse tcp:8000 tcp:8000`을 실행한 뒤, 주소를 `http://localhost:8000/api/v1/`로 넣는다.

`http://` 주소는 개발용 앱에서 이 두 곳만 열려 있다. 제출용 앱은 `https://`만 된다.

**개발용 앱의 logcat을 이슈·PR·노션·채팅에 붙이지 않는다.** 카카오 앱 키가 들어 있다.

## 3. 릴리스 키 만들기 (민태홍, 한 번만)

이 키를 잃으면 이미 깔린 앱 위에 새 버전을 덮어 깔 수 없다. **파일과 비밀번호를 컴퓨터 밖에도 하나 더 보관한다.** 저장소·노션·채팅에는 올리지 않는다.

1. 키를 만든다. 비밀번호를 물으면 영문과 숫자로 6자 이상 정한다. 입력해도 화면에 안 보이는 것이 정상이다.

```powershell
& "C:\Program Files\Android\Android Studio\jbr\bin\keytool.exe" -genkeypair -keystore "$HOME\mysterytrip-release.jks" -alias mysterytrip -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=Mystery Trip"
```

2. `local.properties`에 세 줄을 더한다. 경로는 Windows에서도 `/`로 쓰고, 드라이브 글자 뒤의 `:` 앞에 `\`를 붙인다. 안 붙이면 린트가 실패한다.

```properties
RELEASE_STORE_FILE=C\:/Users/<사용자 이름>/mysterytrip-release.jks
RELEASE_STORE_PASSWORD=<방금 정한 비밀번호>
RELEASE_KEY_ALIAS=mysterytrip
```

## 4. 제출용 앱

1. `local.properties`에 `KAKAO_NATIVE_APP_KEY`와 `API_BASE_URL`(배포된 서버 주소, `https://`)이 있는지 본다. 서버 주소가 `https://`로 시작하지 않으면 빌드가 멈춘다. 카카오 키는 비어 있어도 빌드되지만 지도가 안 나온다.
2. 전에 낸 적이 있으면 `app/build.gradle.kts`의 `versionCode`를 1 올린다.
3. 빌드한다.

```powershell
.\gradlew.bat clean testDebugUnitTest lintDebug assembleRelease
```

4. `app\build\outputs\apk\release\app-release.apk`가 제출할 파일이다. 이름이 `app-release-unsigned.apk`면 3장의 설정이 빠진 것이고, 그 파일은 깔리지 않는다.
5. 5장대로 이 APK의 키 해시를 카카오 콘솔에 등록한다 (처음 한 번).
6. 실제 휴대폰에 깔아 확인한다. 개발용 앱이 깔려 있으면 서명이 달라 설치가 거부되니 먼저 지운다.

```powershell
& "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe" install -r app\build\outputs\apk\release\app-release.apk
```

**낼 때마다 볼 것:** 조건 입력부터 완주까지, 지도, 사진 미션, 돌아갈 시간 알림, 가까이 가면 열림. 제출용은 코드를 줄여서(R8) 만들기 때문에 개발용이 된다고 제출용도 된다고 볼 수 없다.

## 5. 카카오에 키 해시 등록

APK에서 바로 구한다. 비밀번호가 필요 없다. 첫 줄의 경로만 확인할 APK로 바꾼다.

```powershell
$apk = "app\build\outputs\apk\release\app-release.apk"
$tools = (Get-ChildItem "$env:LOCALAPPDATA\Android\Sdk\build-tools" | Sort-Object { [version]($_.Name -replace '-.*') } | Select-Object -Last 1).FullName
$sha1 = (& "$tools\apksigner.bat" verify --print-certs $apk | Select-String 'SHA-1 digest: (\w+)' | Select-Object -First 1).Matches[0].Groups[1].Value
[Convert]::ToBase64String([byte[]]($sha1 -split '(..)' -ne '' | ForEach-Object { [Convert]::ToByte($_, 16) }))
```

나온 글자(`=`로 끝난다)를 카카오 개발자 콘솔 → 팀 앱 → 앱 키 → 네이티브 앱 키 → Android 플랫폼의 **키 해시**에 추가한다. 이미 있는 값은 팀원의 디버그 키이니 지우지 않는다. 패키지 이름은 `com.taetaeso.mysterytrip`이다.

## 6. 제출용 빌드에만 있는 규칙 (`app/proguard-rules.pro`)

- 카카오 SDK 클래스는 줄이지 않는다. 네이티브 코드가 이름으로 부른다.
- `Log.v`·`Log.d`·`Log.i`를 뺀다. 카카오 SDK가 인증할 때 앱 키를 `Log.d`로 찍기 때문이다. 우리 코드의 로그도 함께 빠진다.
- 앱 키 자체는 APK 안에 있다. 카카오는 패키지 이름과 키 해시로 우리 앱인지 확인한다. 서버용 키는 앱에 넣지 않는다.
