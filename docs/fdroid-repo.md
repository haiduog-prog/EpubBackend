# Repo F-Droid tự host

Repo F-Droid chạy trên chính VPS này. Người dùng cài một app F-Droid (Droid-ify hoặc F-Droid), thêm địa chỉ repo một lần, sau đó cài và cập nhật app của mình qua đó. Mỗi lần phát hành APK bằng trang quản trị hoặc script (xem [android-app-updates.md](android-app-updates.md)), APK tự được chép sang repo F-Droid.

## Cách hoạt động

- Thư mục `fdroid/` ở gốc repo trên VPS (đã nằm trong `.gitignore`) chứa: `config.yml`, `keystore.p12` (khóa ký repo), `metadata/`, `repo/`, `archive/` và `incoming/`.
- Dịch vụ compose `fdroid` (`deploy/fdroid/`) chạy `fdroid init` lần đầu, rồi cứ 20 giây kiểm tra `fdroid/incoming/*.apk`. Có APK thì kiểm tra chữ ký, chuyển vào `repo/` và chạy `fdroid update --create-metadata`. APK hỏng bị chuyển sang `incoming/rejected/`.
- App ghi APK vào `fdroid/incoming` (mount tại `/app/fdroid-incoming`, biến `FDROID_INCOMING_DIR`) ngay sau khi phát hành thành công. Lỗi ở bước này không làm hỏng việc phát hành; trang quản trị chỉ hiện dòng "Đã gửi sang F-Droid" khi chép được.
- Caddy phục vụ `/fdroid/repo/` và `/fdroid/archive/` dưới dạng file tĩnh. Chỉ hai thư mục này được mount vào Caddy, nên `config.yml` và `keystore.p12` không thể tải được. Không bật liệt kê thư mục.

## Cài đặt một lần trên VPS

1. Tạo thư mục (để Caddy và app mount được ngay):

   ```
   cd /opt/EpubBackend
   mkdir -p fdroid/incoming fdroid/repo fdroid/archive
   ```

2. Thêm vào `.env.vps`:

   ```
   FDROID_REPO_URL=https://<domain>/fdroid/repo
   FDROID_REPO_NAME=EpubBackend apps        # tùy chọn
   FDROID_REPO_DESCRIPTION=Mô tả ngắn       # tùy chọn
   ```

   `FDROID_REPO_URL` bắt buộc. Thiếu thì dịch vụ chỉ in cảnh báo rồi chờ. `ANDROID_PACKAGE_NAME` cũng bắt buộc: thiếu thì app không chép APK sang F-Droid. Đổi domain sau này chỉ cần sửa `FDROID_REPO_URL` (hoặc `FDROID_REPO_NAME`) rồi chạy `docker compose --env-file .env.vps -f docker-compose.vps.yml up -d fdroid` (`restart` KHÔNG nạp lại env), nhưng người dùng cũ phải thêm lại repo vì địa chỉ đã đổi.

3. Deploy và restart caddy (Caddyfile và mount mới):

   ```
   bash deploy.sh
   docker compose --env-file .env.vps -f docker-compose.vps.yml up -d --force-recreate caddy
   ```

4. Đọc fingerprint và link thêm repo:

   ```
   docker compose --env-file .env.vps -f docker-compose.vps.yml logs fdroid | grep -E "Fingerprint|Link them"
   ```

   Link có dạng `https://<domain>/fdroid/repo?fingerprint=<SHA-256>`.

## SAO LƯU KHÓA KÝ REPO

Lần chạy đầu `fdroid init` sinh `fdroid/keystore.p12` và `fdroid/config.yml` (mật khẩu keystore nằm trong config). Mất hai file này thì mọi người dùng phải xóa repo cũ và thêm lại repo mới. Sao lưu ngay, từ máy của bạn:

```
scp user@<vps>:/opt/EpubBackend/fdroid/keystore.p12 user@<vps>:/opt/EpubBackend/fdroid/config.yml ./fdroid-backup/
```

Cất bản sao ở nơi an toàn, không đưa vào git.

## Người dùng thêm repo

1. Cài Droid-ify (hoặc F-Droid).
2. Mở link `https://<domain>/fdroid/repo?fingerprint=<SHA-256>` trên điện thoại (hoặc dán vào mục "Thêm repo"). Fingerprint trong link giúp app xác nhận đúng khóa ký.
3. Có thể quét mã QR tại `https://<domain>/fdroid/repo/index.html` (fdroidserver tự sinh trang này kèm `index.png` và fingerprint).

## Sửa thông tin app

Lần đầu thấy APK mới, fdroid tạo `fdroid/metadata/<package>.yml` với tên lấy từ APK. Sửa file này để có `Name`, `Summary`, `Description`, `WebSite`..., rồi restart dịch vụ `fdroid` (hoặc đợi lần phát hành kế tiếp) để index được dựng lại:

```
docker compose --env-file .env.vps -f docker-compose.vps.yml restart fdroid
```

Mục `Categories` ban đầu là tên thư mục (`fdroid`); đổi thành tên thể loại bạn muốn.

## Chung sống với bộ cập nhật trong app

Rollback (force) trong trang quản trị chỉ ảnh hưởng `latest.json`; client F-Droid vẫn gợi ý bản có versionCode cao nhất. Bộ cập nhật trong app (`/api/app-updates/android/latest`) và F-Droid dùng cùng một file APK, cùng khóa ký và cùng versionCode, nên không xung đột: Android coi đây là một app, bản nào có versionCode cao hơn thì thắng. Giữ nguyên một keystore ký APK cho cả hai đường.

Lưu ý: từ khi Android áp dụng xác minh nhà phát triển (developer verification), việc cài app ngoài Google Play có thể cần nhà phát triển đã đăng ký, kể cả khi cài qua F-Droid; hãy kiểm tra yêu cầu hiện hành.

## Kiểm tra và xử lý sự cố

- Xem log: `docker compose --env-file .env.vps -f docker-compose.vps.yml logs -f fdroid`.
- Ghi tay một APK vào repo: chép vào `fdroid/incoming/` (tên kết thúc `.apk`).
- `fdroid update` lỗi do `oscrypto` ("Error detecting the version of libcrypto"): xảy ra khi bản oscrypto trên PyPI không đọc được chuỗi phiên bản OpenSSL 3. Khi đó cần bản oscrypto đã vá trong `deploy/fdroid/Dockerfile`.
- Phiên bản `fdroidserver` được cố định trong `deploy/fdroid/Dockerfile` (2.4.6, đã chạy thử `fdroid init` và `fdroid update` cục bộ trên Windows). Khi nâng phiên bản, thử lại với APK mẫu `tests/fixtures/android/probe-1.0.3.apk`.
