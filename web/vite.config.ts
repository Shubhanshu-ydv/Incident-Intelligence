import { defineConfig } from "vite";

// Keep the renderer cacheable independently of edits to the assistant model.
export default defineConfig({
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes("/three/build/")) return "three";
          if (id.includes("/@supabase/")) return "supabase";
        },
      },
    },
  },
});
