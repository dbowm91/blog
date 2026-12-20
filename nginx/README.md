# Nginx Configuration (Optional)

This directory contains the optional nginx reverse proxy for DevLog. It is enabled only by the Compose `reverse-proxy` profile; the default production profile remains available on `127.0.0.1:5000`. A host-level reverse proxy is also supported. See [DEPLOY.md § Reverse Proxy Setup](../DEPLOY.md#9-reverse-proxy-setup).

## Certificates

The bundled nginx config expects these files inside the nginx container:

```text
/etc/nginx/certs/fullchain.pem
/etc/nginx/certs/privkey.pem
```

Both Compose files mount `${NGINX_CERT_DIR:-./nginx/certs}:/etc/nginx/certs:ro`. `NGINX_CERT_DIR` defaults to the repository-local `./nginx/certs` directory, relative to the Compose project directory. Put the certificate chain at `fullchain.pem` and the private key at `privkey.pem`. No certificate files are committed; `nginx/certs/.gitkeep` is only a placeholder, and the reverse-proxy service will not start until both files exist.

For a syntax check, create a temporary self-signed test certificate, then run `nginx -t` in the nginx image:

```bash
export NGINX_CERT_DIR="${NGINX_CERT_DIR:-./nginx/certs}"
mkdir -p "$NGINX_CERT_DIR"
openssl req -x509 -nodes -days 1 -newkey rsa:2048 -keyout "$NGINX_CERT_DIR/privkey.pem" -out "$NGINX_CERT_DIR/fullchain.pem" -subj "/CN=localhost"
docker run --rm \
  -v "$(pwd)/nginx/nginx.conf:/etc/nginx/nginx.conf:ro" \
  -v "$(pwd)/nginx/conf.d:/etc/nginx/conf.d:ro" \
  -v "$NGINX_CERT_DIR:/etc/nginx/certs:ro" \
  nginx:alpine nginx -t
```

The test certificate is not suitable for public traffic. Replace it with a valid certificate before enabling the profile on a public deployment.

## Static and Upload Requests

The generic `/static/` location proxies to `http://blog:5000` with one-year immutable cache headers. Flask serves the static asset paths and owns the application upload/media routes. In the bundled Compose profile, the more specific `/static/uploads/` location aliases local files from the read-only `/data/uploads/` volume, while the attachment regex serves generated `.attachment` files with `Content-Disposition: attachment` and `nosniff`. Other media routes, including download handlers, are proxied to Flask.

nginx chooses an exact location first, then the longest matching prefix; regex locations are checked unless the selected prefix uses `^~`. The upload prefix is longer than the generic static prefix, and the attachment regex remains eligible because the upload prefix is not marked `^~`. These specific upload handlers precede the generic static proxy in `blog.conf`.

## What It Provides

- TLS termination with externally provisioned certificates
- HTTP-to-HTTPS redirect
- Rate limiting (login: 5 req/min, admin: 20 req/min)
- Security headers (HSTS, CSP, X-Frame-Options, etc.)
- Proxying of Flask static and application routes, with direct aliases for local upload files
- Gzip compression

## What It Does NOT Provide

- Automatic certificate management or renewal
- A valid public certificate when using the temporary test certificate above
