FROM node:22.16-alpine3.22 AS dependencies
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

FROM node:22.16-alpine3.22 AS builder
WORKDIR /app
ARG NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_BASE_URL=$NEXT_PUBLIC_API_BASE_URL
COPY --from=dependencies /app/node_modules ./node_modules
COPY . .
RUN npm run build

FROM node:22.16-alpine3.22 AS runner
WORKDIR /app
ENV NODE_ENV=production
COPY --from=builder --chown=node:node /app ./
EXPOSE 3000
USER node
CMD ["npm", "run", "start"]
