# SnowFox mTLS Setup Guide

This guide explains how to install and use the cryptographic client certificates required to access the private services on `rubait.top`.

## 1. Browser Installation (Chrome, Firefox, Edge, etc.)

To access services like Vaultwarden, SearXNG, or Element Web from a browser, you must import the `.p12` certificate.

1.  **Locate your certificate:** The file is named `rubait.p12`.
2.  **Import to Browser:**
    *   **Chrome/Brave:** Settings → Privacy and security → Security → Manage certificates → Import.
    *   **Firefox:** Settings → Privacy & Security → View Certificates → Your Certificates → Import.
3.  **Password:** Use `snowfox` (or the one provided during generation).
4.  **Usage:** When you visit a locked site (e.g., `https://vault.rubait.top`), the browser will show a popup. Select the "rubait" certificate.

## 2. Git CLI Configuration

Since `git.rubait.top` is locked, your terminal needs the certificate to push/pull code.

### Step A: Extract Cert and Key
Git cannot read the `.p12` file directly. You must extract the components:

```bash
# Extract the certificate
openssl pkcs12 -in rubait.p12 -clcerts -nokeys -out rubait-git.crt -passin pass:snowfox

# Extract the private key
openssl pkcs12 -in rubait.p12 -nocerts -nodes -out rubait-git.key -passin pass:snowfox
```

### Step B: Configure Git
Run these commands to tell Git to use your "ID card" for the SnowFox server:

```bash
git config --global http."https://git.rubait.top/".sslCert /absolute/path/to/rubait-git.crt
git config --global http."https://git.rubait.top/".sslKey /absolute/path/to/rubait-git.key
```

## 3. Mobile Devices

### Android
1. Transfer `rubait.p12` to your phone.
2. Settings → Security → Install from storage → **VPN & app user certificate**.
3. Select the file and enter password `snowfox`.

### iOS
1. Send `rubait.p12` to yourself via AirDrop or iCloud.
2. Open the file; it will download a profile.
3. Settings → General → VPN & Device Management → Install the profile.
4. **Crucial:** Settings → General → About → Certificate Trust Settings → Enable full trust for the certificate.

## 4. Troubleshooting

*   **400 Bad Request:** This means Nginx did not receive a certificate. Ensure you imported it and selected it in the browser popup.
*   **Locked out?** Use Tailscale as a backdoor to access the Proxmox host and Nginx configs on CT101.
