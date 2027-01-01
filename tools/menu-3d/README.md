# Menu page 3D food

`menu-3d.mjs` is the source of `frontend/js/menu-3d.js` (three.js and our code in one file,
because the site has no build step and only allows its own scripts).

After a change: `npm install`, then `npm run build` in this folder, and commit both files.

- `SERVE`: what lies where on the leaf. `LIQUID`: how sambar and chutney look.
- `food`: how each dish is modelled. Surface photos: `frontend/assets/images/menu-3d`.
- Devices without WebGL get the flat version, `frontend/js/menu-serve.js`.
