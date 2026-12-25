import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
export default defineConfig(({mode})=>{
  const apiPort=loadEnv(mode,'.','JIAOWOSAI_').JIAOWOSAI_API_PORT||'8000';
  return {plugins:[react()],server:{host:'127.0.0.1',proxy:{'/api':'http://127.0.0.1:'+apiPort}},build:{rollupOptions:{output:{manualChunks(id){if(id.includes('/node_modules/recharts/')||id.includes('/node_modules/d3-'))return 'charts';if(id.includes('/node_modules/react/')||id.includes('/node_modules/react-dom/')||id.includes('/node_modules/react-router'))return 'react-vendor'}}}}};
});
