# Dịch vụ F-Droid: dựng và ký index cho repo F-Droid tự host (xem docs/fdroid-repo.md).
FROM python:3.11-slim-bookworm

# openjdk-17-jdk-headless: java, keytool (fdroid init sinh keystore), jar và jarsigner (fdroid update đóng gói và ký index.jar).
# apksigner: ký index và kiểm tra APK. git: GitPython (fdroidserver import) cần binary git.
RUN apt-get update \
    && apt-get install -y --no-install-recommends openjdk-17-jdk-headless apksigner git \
    && rm -rf /var/lib/apt/lists/*

# Phiên bản đã chạy thử cục bộ (fdroid init + fdroid update). setuptools<81: fdroid init còn import pkg_resources.
# Nếu fdroid báo lỗi oscrypto "Error detecting the version of libcrypto" trên OpenSSL 3, xem docs/fdroid-repo.md.
RUN pip install --no-cache-dir "setuptools<81" fdroidserver==2.4.6

COPY entrypoint.sh /usr/local/bin/fdroid-entrypoint.sh
RUN chmod +x /usr/local/bin/fdroid-entrypoint.sh

WORKDIR /fdroid
ENTRYPOINT ["/usr/local/bin/fdroid-entrypoint.sh"]
