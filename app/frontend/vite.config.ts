import adapter from '@sveltejs/adapter-static';
import { sveltekit } from '@sveltejs/kit/vite';
import { defineConfig } from 'vite';

export default defineConfig({
	plugins: [
		sveltekit({
			compilerOptions: {
				// Force runes mode for the project, except for libraries. Can be removed in svelte 6.
				runes: ({ filename }) =>
					filename.split(/[/\\]/).includes('node_modules') ? undefined : true
			},
			// Single-page app: every route falls back to index.html, data comes from the API.
			adapter: adapter({ fallback: 'index.html' })
		})
	],
	// The FastAPI backend (app/backend). Same origin for the browser, so the session cookie just works.
	server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
	preview: { proxy: { '/api': 'http://127.0.0.1:8000' } }
});
