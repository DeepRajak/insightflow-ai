# For development, started by docker-compose.yml. The live site is built by Vercel.
FROM node:22-alpine

WORKDIR /app

# Install deps first (layer cache)
COPY package.json package-lock.json ./
RUN npm ci

# App source
COPY . .

EXPOSE 3000

CMD ["npm", "run", "dev"]
