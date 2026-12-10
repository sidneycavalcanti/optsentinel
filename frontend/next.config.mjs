/** @type {import('next').NextConfig} */
export default {
  // Navegador fala só com o Next (mesma origem: sem CORS, funciona em TV de NOC / Coolify).
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${process.env.BACKEND_URL ?? "http://localhost:8000"}/api/:path*` }];
  },
};
