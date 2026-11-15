# UI review

Scope: redesigned interface, forms, interactions and responsive layout. Guidelines were read from the current Vercel Web Interface Guidelines. Existing acquisition and replay logic were preserved.

```text
emg_game/static/index.html:12 - pass: semantic controls, labels, skip link, image dimensions and dialog description
emg_game/static/style.css:9 - pass: visible focus, explicit interaction transitions, touch targets and reduced-motion handling
emg_game/static/settings.js:12 - pass: calibration completion and inline error focus
emg_game/static/app.js:76 - pass: mode-specific labels and plain decision copy
```

Chrome checks cover 8 viewports, no horizontal overflow, complete arena visibility, desktop controls, modal interaction and reduced motion. Real hardware and physical touchscreen testing were not repeated for this visual change.
