# ── Stage 1: Build the Three.js IIFE bundle ───────────────────────────────────
FROM node:20-slim AS renderer-builder

WORKDIR /renderer
COPY renderer/package.json renderer/package-lock.json* ./
RUN npm install --frozen-lockfile 2>/dev/null || npm install
COPY renderer/ ./
RUN npm run build


# ── Stage 2: Runtime image ────────────────────────────────────────────────────
FROM python:3.11-slim

# Install Node.js (LTS), Chromium, and required fonts/libs for Puppeteer
RUN apt-get update && apt-get install -y --no-install-recommends \
      curl \
      gnupg \
      ca-certificates \
    && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y --no-install-recommends \
      nodejs \
      chromium \
      chromium-sandbox \
      fonts-liberation \
      fonts-noto-cjk \
      libglib2.0-0 \
      libnss3 \
      libatk1.0-0 \
      libatk-bridge2.0-0 \
      libcups2 \
      libxkbcommon0 \
      libxcomposite1 \
      libxdamage1 \
      libxfixes3 \
      libxrandr2 \
      libgbm1 \
      libasound2 \
    && rm -rf /var/lib/apt/lists/*

# Tell Puppeteer to use system Chromium
ENV PUPPETEER_SKIP_CHROMIUM_DOWNLOAD=true
ENV PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium

WORKDIR /render-worker

# Install Puppeteer as a local package (not global) to use in scripts
COPY scripts/package.json scripts/package-lock.json* ./scripts/
RUN cd scripts && npm install --frozen-lockfile 2>/dev/null || npm install

# Copy render script
COPY scripts/ ./scripts/

# Copy built renderer artefacts from Stage 1
COPY --from=renderer-builder /renderer/dist ./renderer/dist
COPY --from=renderer-builder /renderer/index.html ./renderer/

# Swap the script tag in index.html to use the built dist file
RUN sed -i \
      's|<script src="./src/scene.ts" type="module">|<script src="./dist/scene.iife.js">|g' \
      ./renderer/index.html || true

# Verify node / chromium are available
RUN node --version && chromium --version

# Default command – run a render job
# Override with: docker run ... node scripts/render.js plan.json output.png
CMD ["node", "scripts/render.js", "--help"]
