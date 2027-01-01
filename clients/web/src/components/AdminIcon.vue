<script setup lang="ts">
const paths = {
    search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",
    logout: "M10 3H4v18h6M10 12h11m-5-5 5 5-5 5",
    home: "M3 10 12 3l9 7v11h-6v-7H9v7H3Z",
    bookmark: "M5 3h14v18l-7-5-7 5Z",
    globe: "M22 12A10 10 0 1 1 2 12A10 10 0 1 1 22 12M2 12H22M12 2Q3 12 12 22Q21 12 12 2Z",
    music: "M9 18V5L21 3V16M9 18A3 3 0 1 1 3 18A3 3 0 1 1 9 18M21 16A3 3 0 1 1 15 16A3 3 0 1 1 21 16",
    heart: "M12 21L4 13C-2 6 6 0 12 6C18 0 26 6 20 13Z",
    star: "M12 2L15 9L22 10L17 15L18 22L12 18L6 22L7 15L2 10L9 9Z",
    issues: "M5 22V3h9l1 3h6v10h-8l-1-3H5",
    announcements: "M3 9h6l11-6v18L9 15H3z M9 9v6 M5 15l2 6h3l-2-6",
    activity: "M2 12h5l3-9 4 18 3-9h5",
    server: "M4 3h16a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z M4 14h16a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2z M6 6.5h.5 M6 17.5h.5",
    dashboard: "M3 3h7v10H3z M14 3h7v6h-7z M3 17h7v4H3z M14 13h7v8h-7z",
    libraries: "M4 4v16 M8 4v16 M12 4v16 M16 5l4 14",
    users: "M15 20v-2a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4v2 M13 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M17 4a4 4 0 0 1 0 7.5 M18 14a4 4 0 0 1 3 4v2",
    jobs: "M3 6l2 2 4-5 M12 6h9 M3 14l2 2 4-5 M12 14h9 M12 20h9",
    database: "M3 6a9 3.5 0 1 0 18 0 9 3.5 0 1 0-18 0 M3 6v12a9 3.5 0 0 0 18 0V6 M3 12a9 3.5 0 0 0 18 0",
    folderSearch: "M8 19H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2v3 M18.5 15.5a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M17.5 18.5 21 22",
    tag: "M3 5a2 2 0 0 1 2-2h7l9 9a2 2 0 0 1 0 2.8L14.8 21a2 2 0 0 1-2.8 0l-9-9z M8 7a1 1 0 1 0 0 2 1 1 0 1 0 0-2",
    eraser: "M7 20l-4-4a2 2 0 0 1 0-3l10-10a2 2 0 0 1 3 0l5 5a2 2 0 0 1 0 3l-9 9H7z M7 9l8 8 M12 20h10",
    logs: "M5 4h15v16H5z M3 7h4 M3 12h4 M3 17h4 M11 9h5 M11 14h5",
    settings: "M3 7h4m6 0h8M3 17h8m6 0h4 M13 7a3 3 0 1 1-6 0 3 3 0 1 1 6 0 M17 17a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
    playback: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M10 8l6 4-6 4z",
    segments: "M4 5l11 7-11 7z M19 5v14",
    transcoding: "M2 4h20v14H2z M8 21h8 M12 18v3 M10 8l5 3-5 3z",
    movie: "M3 10h18v10H3z M3 10L2 6l18-4 1 4z M7 5l3 3 M13 4l3 3",
    tv_show: "M2 7h20v14H2z M8 2l4 5 5-5",
    folder: "M2 5h8l2 3h10v12H2z",
    scan: "M20 5v5h-5 M4 19v-5h5 M4 10a8 8 0 0 1 16-1 M20 14a8 8 0 0 1-16 1",
    edit: "M4 16L17 3l4 4-13 13-5 1z M14 6l4 4",
    check: "M5 12l4 4 10-10",
    plus: "M12 5v14 M5 12h14",
    up: "M6 15l6-6 6 6",
    down: "M6 9l6 6 6-6",
    more: "M5 12h.2M12 12h.2M19 12h.2",
    remove: "M3 6h18 M9 6V3h6v3 M5 6l1 15h12l1-15 M10 10v7 M14 10v7",
};
defineProps<{ name: keyof typeof paths }>();
</script>
<template>
    <svg
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        :stroke-width="name === 'more' ? 3.5 : 1.75"
        stroke-linecap="round"
        stroke-linejoin="round"
        aria-hidden="true"
        class="shrink-0"
    >
        <path :d="paths[name]" />
    </svg>
</template>
