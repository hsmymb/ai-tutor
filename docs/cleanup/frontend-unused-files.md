# Frontend unused-file audit

Audit date: 2026-08-07. Scope is `frontend/`; generated `dist/` and `node_modules/` are excluded from reference searches.

| Candidate | Evidence command / result | Action |
| --- | --- | --- |
| `README*.md`, `CHANGELOG*.md` | Repository-wide `rg` finds no runtime, build, route, CSS, or documentation link to these Art Design Pro template documents; project documentation lives at repository root. | Delete |
| `LICENSE` | Legal provenance file, independent of runtime references. | Keep |
| `src/mock/temp/*` | Exact symbol/path searches find `commentDetail` only in `comment-widget`; `formData`, `commentList`, and `articleList` have no consumers outside their own files. | Delete with unused comment widget |
| `src/components/business/comment-widget/*` | `rg "CommentWidget|comment-widget" frontend/src` finds only the component and its private mock import; no route, view, config, or dynamic loader references it. | Delete |
| `src/mock/upgrade/changeLog.ts` | `App.vue` imports `systemUpgrade` through `utils/sys`, and `utils/sys/upgrade.ts` imports `upgradeLogList`. | Keep |
| Unused banners, chart/card wrappers, editor/import/export/media demo components | Exact PascalCase and kebab-case searches find only each component's `defineOptions` declaration and template changelog text. `unplugin-vue-components` only resolves names that occur in templates; no route/view/config or `import.meta.glob` includes these component directories. | Delete audited list below |
| `assets/images/cover/*` | Referenced only by deleted `mock/temp/articleList.ts`. | Delete |
| `assets/images/3d/*` | `icon1.webp` is referenced only by deleted `ArtCardBanner`; `icon2`–`icon8` have no references. | Delete |
| `assets/images/safeguard/server.png`, `assets/images/draw/draw1.png` | Exact alias, relative-path, filename, SCSS URL, and Vite config searches return no source references. | Delete |
| `assets/images/avatar/avatar7.webp`–`avatar9.webp` | Referenced only by deleted `mock/temp/formData.ts`; avatars 1–6 and 10 remain used by enabled notification/chat components. | Delete 7–9; keep others |
| `scripts/clean-dev.ts` and `clean:dev` | Script is not part of build/runtime and is an unsafe template-pruning utility that rewrites routes/locales. | Delete script and package command |
| Editor/export/demo-media dependencies | After deleting their only components, exact package-name searches find no source imports for WangEditor, `file-saver`, `qrcode.vue`, `xgplayer`, `xlsx`, `vue-img-cutter`, or `tsx`; their Vite prebundle entries and ambient declarations were removed too. | Remove dependencies |
| `pnpm-lock.yaml` | The verified workflow and committed dependency state use `npm` plus `package-lock.json`; retaining a second lockfile permits dependency drift. | Delete |
| `src/mock/upgrade`, enabled global components, settings preview images | `App.vue`, `config/modules/component.ts`, and `config/assets/images.ts` contain active imports/dynamic imports. | Keep |

## Audited unused component list

- `components/core/banners/art-basic-banner`
- `components/core/banners/art-card-banner`
- `components/core/cards/art-bar-chart-card`
- `components/core/cards/art-data-list-card`
- `components/core/cards/art-donut-chart-card`
- `components/core/cards/art-image-card`
- `components/core/cards/art-line-chart-card`
- `components/core/cards/art-progress-card`
- `components/core/cards/art-stats-card`
- `components/core/cards/art-timeline-list-card`
- `components/core/charts/art-dual-bar-compare-chart`
- `components/core/charts/art-h-bar-chart`
- `components/core/charts/art-k-line-chart`
- `components/core/charts/art-map-chart`
- `components/core/charts/art-radar-chart`
- `components/core/charts/art-scatter-chart`
- `components/core/forms/art-excel-export`
- `components/core/forms/art-excel-import`
- `components/core/forms/art-wang-editor`
- `components/core/media/art-cutter-img`
- `components/core/media/art-video-player`

The production build is rerun after each deletion group. Any candidate that becomes required by TypeScript or Vite is reclassified as keep.
