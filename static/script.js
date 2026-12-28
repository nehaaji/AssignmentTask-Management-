// Theme, navigation and deterministic course colors
const userKey = "planit-" + document.body.dataset.user;
function readLocal(key, fallback) {
    try { return JSON.parse(localStorage.getItem(key)) ?? fallback; }
    catch { return fallback; }
}
function writeLocal(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); }
    catch { /* The app continues to work without local storage. */ }
}
const themeButton = document.getElementById("themeButton");
let theme = readLocal("planit-theme", "light") === "dark" ? "dark" : "light";
function applyTheme() {
    document.documentElement.dataset.theme = theme;
    themeButton.textContent = theme === "dark" ? "Light mode" : "Dark mode";
    themeButton.setAttribute("aria-pressed", theme === "dark");
    writeLocal("planit-theme", theme);
}
themeButton.addEventListener("click", () => {
    theme = theme === "dark" ? "light" : "dark";
    applyTheme();
});
applyTheme();

function updateNavigation() {
    const hash = location.hash || "#overview";
    document.querySelectorAll(".sidebar nav a").forEach(link => {
        link.classList.toggle("active", link.getAttribute("href") === hash);
    });
    const target = document.getElementById(hash.slice(1));
    if (target && target.matches("[data-task]")) {
        const details = target.querySelector("details");
        if (details) details.open = true;
    }
}
window.addEventListener("hashchange", updateNavigation);
updateNavigation();

document.querySelectorAll("[data-course-color]").forEach(badge => {
    let hash = 0;
    for (const character of badge.dataset.courseColor.toLowerCase()) {
        hash = (hash * 31 + character.charCodeAt(0)) >>> 0;
    }
    badge.classList.add("color-" + (hash % 6));
});

// Live search, filters and sorting
const tableBody = document.getElementById("taskRows");
const rows = Array.from(tableBody.querySelectorAll("[data-task]"));
const searchInput = document.getElementById("searchInput");
const priorityFilter = document.getElementById("priorityFilter");
const statusFilter = document.getElementById("statusFilter");
const courseFilter = document.getElementById("courseFilter");
const sortSelect = document.getElementById("sortSelect");
const priorityOrder = { high: 0, medium: 1, low: 2 };

function refreshTable() {
    let visible = 0;
    rows.forEach(row => {
        const matches = row.dataset.search.toLowerCase().includes(searchInput.value.toLowerCase().trim())
            && (priorityFilter.value === "all" || row.dataset.priority === priorityFilter.value)
            && (statusFilter.value === "all" || row.dataset.status === statusFilter.value)
            && (courseFilter.value === "" || row.dataset.course === courseFilter.value);
        row.hidden = !matches;
        if (matches) visible++;
    });
    rows.sort((a, b) => {
        switch (sortSelect.value) {
            case "date-desc": return b.dataset.deadline.localeCompare(a.dataset.deadline);
            case "priority": return priorityOrder[a.dataset.priority] - priorityOrder[b.dataset.priority]
                || a.dataset.deadline.localeCompare(b.dataset.deadline);
            case "course": return a.dataset.course.localeCompare(b.dataset.course);
            case "name": return a.dataset.title.localeCompare(b.dataset.title);
            default: return a.dataset.deadline.localeCompare(b.dataset.deadline);
        }
    });
    rows.forEach(row => tableBody.appendChild(row));
    document.getElementById("emptyMessage").hidden = visible !== 0;
}
searchInput.addEventListener("input", refreshTable);
[priorityFilter, statusFilter, courseFilter, sortSelect].forEach(input => input.addEventListener("change", refreshTable));
refreshTable();

// Confirm soft deletion; assignments can be restored in Trash.
document.querySelectorAll(".delete-form").forEach(form => {
    form.addEventListener("submit", event => {
        if (!confirm("Move this assignment to Trash? You can restore it later.")) event.preventDefault();
    });
});

// Kanban drag and drop. The normal Move buttons also work without dragging.
const csrf = document.querySelector('meta[name="csrf-token"]').content;
let draggedId = null;
let moving = false;
document.querySelectorAll("[data-card]").forEach(card => {
    card.addEventListener("dragstart", event => {
        draggedId = card.dataset.card;
        event.dataTransfer.setData("text/plain", draggedId);
        event.dataTransfer.effectAllowed = "move";
        card.classList.add("dragging");
    });
    card.addEventListener("dragend", () => {
        draggedId = null;
        card.classList.remove("dragging");
        document.querySelectorAll("[data-column]").forEach(col => col.classList.remove("drop-target"));
    });
});
document.querySelectorAll("[data-column]").forEach(column => {
    column.addEventListener("dragover", event => {
        if (!draggedId) return;
        event.preventDefault();
        column.classList.add("drop-target");
    });
    column.addEventListener("dragleave", event => {
        if (!column.contains(event.relatedTarget)) column.classList.remove("drop-target");
    });
    column.addEventListener("drop", async event => {
        event.preventDefault();
        column.classList.remove("drop-target");
        if (!draggedId || moving) return;
        const id = draggedId;
        moving = true;
        const data = new URLSearchParams({status: column.dataset.column, csrf_token: csrf});
        try {
            const response = await fetch("/status/" + encodeURIComponent(id), {
                method: "POST", body: data, headers: {"X-Planit-Board": "1"}
            });
            if (response.status !== 204) throw new Error("Could not move task");
            location.hash = "board";
            location.reload();
        } catch {
            document.getElementById("boardMessage").textContent = "Could not move the assignment. Refresh and try again.";
            moving = false;
        }
    });
});

// Local monthly calendar
const calendarGrid = document.getElementById("calendarGrid");
const calendarTitle = document.getElementById("calendarTitle");
let currentDate = new Date();
function formatDate(day) {
    return day.getFullYear() + "-" + String(day.getMonth() + 1).padStart(2, "0") + "-" + String(day.getDate()).padStart(2, "0");
}
function renderCalendar() {
    calendarGrid.replaceChildren();
    const year = currentDate.getFullYear();
    const month = currentDate.getMonth();
    const first = new Date(year, month, 1).getDay();
    const days = new Date(year, month + 1, 0).getDate();
    calendarTitle.textContent = currentDate.toLocaleDateString("en-US", {month: "long", year: "numeric"});
    for (let i = 0; i < first; i++) calendarGrid.appendChild(document.createElement("div"));
    for (let day = 1; day <= days; day++) {
        const box = document.createElement("div");
        const deadline = formatDate(new Date(year, month, day));
        box.className = "calendar-day";
        if (deadline === formatDate(new Date())) box.classList.add("today");
        const number = document.createElement("strong");
        number.textContent = day;
        box.appendChild(number);
        rows.forEach(row => {
            if (row.dataset.deadline !== deadline) return;
            const event = document.createElement("a");
            event.href = "#task-" + row.dataset.id;
            event.className = "calendar-event";
            if (row.dataset.status === "completed") event.classList.add("completed");
            event.textContent = row.dataset.title;
            event.addEventListener("click", () => {
                searchInput.value = "";
                priorityFilter.value = "all";
                statusFilter.value = "all";
                courseFilter.value = "";
                refreshTable();
            });
            box.appendChild(event);
        });
        calendarGrid.appendChild(box);
    }
}
document.getElementById("previousMonth").onclick = () => {
    currentDate = new Date(currentDate.getFullYear(), currentDate.getMonth() - 1, 1);
    renderCalendar();
};
document.getElementById("nextMonth").onclick = () => {
    currentDate = new Date(currentDate.getFullYear(), currentDate.getMonth() + 1, 1);
    renderCalendar();
};
renderCalendar();

// Focus timer, per user and browser. The deadline rather than a decrementing
// counter is stored so that a refresh or background tab does not pause time.
const timerKey = userKey + "-timer";
const timerMinutes = document.getElementById("timerMinutes");
const timerDisplay = document.getElementById("timerDisplay");
const timerStart = document.getElementById("timerStart");
const timerReset = document.getElementById("timerReset");
const timerMessage = document.getElementById("timerMessage");
const sessionCount = document.getElementById("sessionCount");
const defaults = {minutes: 25, remaining: 1500, end: null, sessions: 0};
let timer = readLocal(timerKey, defaults);
if (!timer || ![15,25,45,60].includes(timer.minutes) || !Number.isFinite(timer.remaining)) timer = {...defaults};
timerMinutes.value = String(timer.minutes);
function updateTimer() {
    if (timer.end !== null) {
        timer.remaining = Math.max(0, Math.ceil((timer.end - Date.now()) / 1000));
        if (timer.remaining === 0) {
            // Read latest state to avoid counting the same session twice in two tabs.
            const latest = readLocal(timerKey, timer);
            if (latest.end === timer.end) {
                timer.sessions++;
                timer.end = null;
                writeLocal(timerKey, timer);
            } else {
                timer = latest;
            }
            timerMessage.textContent = "Focus session complete! Take a break.";
        }
    }
    const minutes = Math.floor(timer.remaining / 60);
    const seconds = timer.remaining % 60;
    timerDisplay.textContent = String(minutes).padStart(2, "0") + ":" + String(seconds).padStart(2, "0");
    timerStart.textContent = timer.end !== null ? "Pause" : timer.remaining > 0 && timer.remaining < timer.minutes*60 ? "Resume" : "Start";
    timerMinutes.disabled = timer.end !== null;
    sessionCount.textContent = timer.sessions + " completed focus sessions in this browser";
}
timerStart.onclick = () => {
    timerMessage.textContent = "";
    if (timer.end !== null) {
        timer.remaining = Math.max(1, Math.ceil((timer.end - Date.now()) / 1000));
        timer.end = null;
    } else {
        if (timer.remaining === 0) timer.remaining = timer.minutes * 60;
        timer.end = Date.now() + timer.remaining * 1000;
    }
    writeLocal(timerKey, timer);
    updateTimer();
};
function resetTimer() {
    timer.minutes = Number(timerMinutes.value);
    timer.remaining = timer.minutes * 60;
    timer.end = null;
    timerMessage.textContent = "";
    writeLocal(timerKey, timer);
    updateTimer();
}
timerReset.onclick = resetTimer;
timerMinutes.onchange = resetTimer;
window.addEventListener("storage", event => {
    if (event.key === timerKey) {
        timer = readLocal(timerKey, {...defaults});
        timerMinutes.value = String(timer.minutes);
        updateTimer();
    }
});
setInterval(updateTimer, 300);
updateTimer();

// Weekly analytics: convert the data-height values from Flask into CSS heights.
// Keeping the calculation out of inline CSS avoids false VS Code errors.
document.querySelectorAll("[data-height]").forEach(bar => {
    const height = Number(bar.dataset.height);
    if (Number.isFinite(height)) {
        bar.style.height = Math.max(0, Math.min(100, height)) + "%";
    }
});