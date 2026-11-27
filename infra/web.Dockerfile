# ---- Dependencies stage ----
FROM node:20-alpine AS deps
WORKDIR /app
COPY apps/web/package.json ./
RUN npm install

# ---- Local dev stage (hot reload) ----
FROM deps AS dev
WORKDIR /app
COPY apps/web/ .
EXPOSE 3000
CMD ["npm", "run", "dev"]

# ---- Production build stage ----
FROM deps AS builder
WORKDIR /app
COPY apps/web/ .
RUN npm run build

# ---- Minimal production runtime stage ----
FROM node:20-alpine AS runtime
WORKDIR /app
ENV NODE_ENV=production
RUN addgroup --system --gid 1001 nodejs && adduser --system --uid 1001 nextjs

COPY --from=builder --chown=nextjs:nodejs /app/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /app/.next/static ./.next/static
COPY --from=builder --chown=nextjs:nodejs /app/public ./public

USER nextjs
EXPOSE 3000
CMD ["node", "server.js"]
