const API_URL = window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1"
    ? "http://" + window.location.hostname + ":8000"
    : "http://localhost:8000";

let currentSelectedRange = "1h";
let currentContainerId = null;
let currentSocket = null;
let isLiveMode = true;

document.addEventListener("DOMContentLoaded", () => {
    fetchContainers();
    setInterval(fetchContainers, 10000);

    const searchInput = document.getElementById("log-search-input");
    if (searchInput) {
        searchInput.addEventListener("keypress", (e) => {
            if (e.key === "Enter" && !isLiveMode) {
                applyFilters();
            }
        });
    }

    // Event handler pentru închiderea modalului la tasta ESC
    document.addEventListener("keydown", (e) => {
        if (e.key === "Escape") closeModal();
    });

    // Event listener pentru butonul de Alerte din Header
    document.getElementById("open-alerts-btn")?.addEventListener("click", showAlertsModal);
});

// FUNȚII CONTROL MODAL OVERLAY
function openModal() {
    document.getElementById("modal-overlay")?.classList.remove("hidden");
}

function closeModal() {
    document.getElementById("modal-overlay")?.classList.add("hidden");
    document.querySelectorAll(".modal-body").forEach(el => el.classList.add("hidden"));
    
    if (currentSocket) {
        currentSocket.close();
        currentSocket = null;
    }
}

function hideAllModalBodies() {
    document.querySelectorAll(".modal-body").forEach(el => el.classList.add("hidden"));
}

window.closeModal = closeModal;

// 1. Preluarea containerelor & Generare Carduri
async function fetchContainers() {
    const listContainer = document.getElementById("containers-list");
    if (!listContainer) return;

    try {
        const response = await fetch(`${API_URL}/containers`);
        if (!response.ok) throw new Error("Nu s-au putut încărca datele din backend.");
        
        const containers = await response.json();
        listContainer.innerHTML = ""; 

        if (containers.length === 0) {
            listContainer.innerHTML = "<p class='loading'>Nu s-a găsit niciun container pornit.</p>";
            return;
        }

        containers.forEach(c => {
            const card = document.createElement("div");
            
            let statusClass = "exited"; 
            let healthText = c.health ? c.health.toLowerCase() : "unknown";

            if (c.status && c.status.toLowerCase() === "running") {
                if (healthText.includes("unhealthy")) {
                    statusClass = "unhealthy";
                } else {
                    statusClass = "healthy";
                }
            }

            card.className = `container-card ${statusClass}`;
            
            card.innerHTML = `
                <div class="info-group">
                    <h3 style="margin-top:0; color: #f8fafc;">${c.name}</h3>
                    <p style="margin: 4px 0;"><strong>Imagine:</strong> ${Array.isArray(c.image) ? c.image.join(", ") : (c.image || "Nicio etichetă")}</p>
                    <p style="margin: 4px 0;"><strong>Status:</strong> ${c.status}</p>
                    ${c.status && c.status.toLowerCase() === "running" ? `
                        <p style="margin: 4px 0;"><strong>CPU:</strong> ${c.cpu_percent}% &nbsp; <strong>RAM:</strong> ${c.memory_mb} MB</p>
                    ` : ""}
                </div>
                <div style="margin-top: 10px; display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap;">
                    <span class="status-badge ${statusClass}">${c.health}</span>
                    <div style="display: flex; gap: 6px;">
                        <button onclick="event.stopPropagation(); showDetailsModal('${c.id}')" style="background: #475569; color: white; border: none; padding: 6px 10px; border-radius: 4px; font-size: 0.85rem; cursor: pointer;">Detalii</button>
                        <button onclick="event.stopPropagation(); showMetricsModal('${c.id}')" style="background: #38bdf8; color: #0f172a; border: none; padding: 6px 10px; border-radius: 4px; font-weight: bold; font-size: 0.85rem; cursor: pointer;">Vezi Metrici</button>
                        <button onclick="event.stopPropagation(); showLogsModal('${c.id}')" style="background: #2563eb; color: white; border: none; padding: 6px 10px; border-radius: 4px; font-weight: bold; font-size: 0.85rem; cursor: pointer;">Logs</button>
                    </div>
                </div>
            `;

            card.addEventListener("click", () => showDetailsModal(c.id));
            listContainer.appendChild(card);
        });

    } catch (error) {
        console.error(error);
        listContainer.innerHTML = `<p class="loading" style="color: var(--danger)">Eroare de conexiune la API: ${error.message}</p>`;
    }
}

// 2. Afișare Detalii în Modal
async function showDetailsModal(containerId) {
    currentContainerId = containerId;
    hideAllModalBodies();
    
    const detailsContent = document.getElementById("container-details-inner");
    document.getElementById("details-modal-content")?.classList.remove("hidden");
    openModal();

    if (detailsContent) detailsContent.innerHTML = "<p>Se încarcă detaliile...</p>";

    if (currentSocket) {
        currentSocket.close();
        currentSocket = null;
    }

    try {
        const response = await fetch(`${API_URL}/containers/${containerId}`);
        if (!response.ok) throw new Error("Nu s-au putut prelua detaliile containerului.");

        const data = await response.json();

        const envVarsHtml = data.env_vars && data.env_vars.length > 0 
            ? `<pre>${data.env_vars.join("\n")}</pre>` 
            : "<em>Fără variabile de mediu configurate</em>";

        const networksHtml = data.networks && Object.keys(data.networks).length > 0
            ? `<pre>${JSON.stringify(data.networks, null, 2)}</pre>`
            : "<em>Nicio rețea detectată</em>";

        const portsHtml = data.ports && Object.keys(data.ports).length > 0
            ? `<pre>${JSON.stringify(data.ports, null, 2)}</pre>`
            : "<em>Fără porturi expuse</em>";

        const volumesHtml = data.volumes && data.volumes.length > 0
            ? `<pre>${JSON.stringify(data.volumes, null, 2)}</pre>`
            : "<em>Fără volume montate</em>";

        if (detailsContent) {
            detailsContent.innerHTML = `
                <div class="detail-block">
                    <strong>ID Container</strong>
                    <p style="font-family: monospace; background: #0f172a; padding: 5px; border-radius: 4px;">${data.id}</p>
                </div>
                
                <div style="display: flex; gap: 10px; margin: 15px 0;">
                    <button onclick="showMetricsModal('${data.id}')" style="background: #38bdf8; color: #0f172a; border: none; padding: 10px 16px; border-radius: 6px; font-weight: bold; cursor: pointer;">Vezi Metrici Container</button>
                    <button onclick="showLogsModal('${data.id}')" style="background: #0284c7; color: white; border: none; padding: 10px 16px; border-radius: 6px; font-weight: bold; cursor: pointer;">Vezi Logs Live</button>
                </div>

                <div class="detail-block">
                    <strong>Nume</strong>
                    <p>${data.name}</p>
                </div>
                <div class="detail-block">
                    <strong>Variabile de Mediu (Filtrate)</strong>
                    ${envVarsHtml}
                </div>
                <div class="detail-block">
                    <strong>Configurare Rețea</strong>
                    ${networksHtml}
                </div>
                <div class="detail-block">
                    <strong>Porturi Utilizate</strong>
                    ${portsHtml}
                </div>
                <div class="detail-block">
                    <strong>Volume Montate</strong>
                    ${volumesHtml}
                </div>
            `;
        }

    } catch (error) {
        console.error(error);
        if (detailsContent) {
            detailsContent.innerHTML = `<p style="color: var(--danger)">Eroare la încărcarea detaliilor: ${error.message}</p>`;
        }
    }
}
window.showDetailsModal = showDetailsModal;

// 3. Afișare Metrici în Modal
function showMetricsModal(containerId) {
    const idToUse = containerId || currentContainerId;
    if (!idToUse) return;

    currentContainerId = idToUse;
    hideAllModalBodies();
    
    document.getElementById("metrics-modal-content")?.classList.remove("hidden");
    openModal();

    loadMetricsCharts(currentContainerId, currentSelectedRange);
}
window.showMetricsModal = showMetricsModal;

function changeMetricsRange(range) {
    currentSelectedRange = range;

    document.querySelectorAll(".btn-range").forEach(btn => {
        btn.classList.remove("active");
        if (btn.getAttribute("data-range") === range) {
            btn.classList.add("active");
        }
    });

    if (currentContainerId) {
        loadMetricsCharts(currentContainerId, range);
    }
}
window.changeMetricsRange = changeMetricsRange;

// 4. Generare Grafice SVG
async function loadMetricsCharts(containerId, range = "1h") {
    const cpuEl = document.getElementById("cpuChart");
    const ramEl = document.getElementById("ramChart");

    if (cpuEl) cpuEl.innerHTML = "<p style='color:#94a3b8; padding: 10px;'>Se încarcă metricele...</p>";
    if (ramEl) ramEl.innerHTML = "<p style='color:#94a3b8; padding: 10px;'>Se încarcă metricele...</p>";

    try {
        const shortId = containerId.slice(0, 12);
        const response = await fetch(`${API_URL}/containers/${shortId}/metrics?range=${range}`);
        
        if (!response.ok) {
            if (cpuEl) cpuEl.innerHTML = "<p style='color:#ef4444; padding: 10px;'>Eroare la preluarea datelor.</p>";
            if (ramEl) ramEl.innerHTML = "<p style='color:#ef4444; padding: 10px;'>Eroare la preluarea datelor.</p>";
            return;
        }

        const jsonResponse = await response.json();
        const historyData = jsonResponse.data || jsonResponse;

        if (!Array.isArray(historyData) || historyData.length === 0) {
            if (cpuEl) cpuEl.innerHTML = "<p style='color:#94a3b8; padding: 10px;'>Nu există date disponibile pentru acest interval.</p>";
            if (ramEl) ramEl.innerHTML = "<p style='color:#94a3b8; padding: 10px;'>Nu există date disponibile pentru acest interval.</p>";
            return;
        }

        renderSvgChart("cpuChart", historyData, "cpu_percent", "%", "#38bdf8");
        renderSvgChart("ramChart", historyData, "memory_mb", " MB", "#22c55e");

    } catch (error) {
        console.error("Eroare la generarea graficelor SVG:", error);
    }
}

function renderSvgChart(containerId, data, key, unit, color) {
    const containerEl = document.getElementById(containerId);
    if (!containerEl) return;

    const width = 500;
    const height = 180;
    const padding = 25;

    const values = data.map(d => Number(d[key]) || 0);
    const maxVal = Math.max(...values, 1);
    const minVal = 0;

    const points = values.map((val, idx) => {
        const x = padding + (idx / (values.length - 1 || 1)) * (width - 2 * padding);
        const y = height - padding - ((val - minVal) / (maxVal - minVal)) * (height - 2 * padding);
        return `${x.toFixed(1)},${y.toFixed(1)}`;
    });

    const pointsString = points.join(" ");

    const svgHtml = `
        <svg viewBox="0 0 ${width} ${height}" style="width: 100%; height: 180px; overflow: visible;">
            <line x1="${padding}" y1="${padding}" x2="${width - padding}" y2="${padding}" stroke="#334155" stroke-dasharray="4"/>
            <line x1="${padding}" y1="${height / 2}" x2="${width - padding}" y2="${height / 2}" stroke="#334155" stroke-dasharray="4"/>
            <line x1="${padding}" y1="${height - padding}" x2="${width - padding}" y2="${height - padding}" stroke="#334155"/>

            <polyline fill="none" stroke="${color}" stroke-width="3" points="${pointsString}" />

            ${points.map(pt => {
                const [px, py] = pt.split(",");
                return `<circle cx="${px}" cy="${py}" r="4" fill="${color}" />`;
            }).join("")}

            <text x="${padding}" y="${padding - 8}" fill="#94a3b8" font-size="11">Max: ${maxVal.toFixed(1)}${unit}</text>
            <text x="${padding}" y="${height - 5}" fill="#94a3b8" font-size="11">Min: 0${unit}</text>
        </svg>
    `;

    containerEl.innerHTML = svgHtml;
}

// 5. Loguri în Modal (WebSocket & Istoric)
function showLogsModal(containerId) {
    const idToUse = containerId || currentContainerId;
    if (!idToUse) return;

    currentContainerId = idToUse;
    hideAllModalBodies();

    document.getElementById("logs-modal-content")?.classList.remove("hidden");
    openModal();

    switchToLiveMode(currentContainerId);
}
window.showLogsModal = showLogsModal;

function connectToLogs(containerId) {
    const idToUse = containerId || currentContainerId;
    if (!idToUse) return;

    const logsContent = document.getElementById("logs-content");
    if (currentSocket) currentSocket.close();

    if (logsContent) logsContent.textContent = "Conectare...\n";

    const wsUrl = `ws://${window.location.hostname}:8000/ws/logs/${idToUse}`;
    currentSocket = new WebSocket(wsUrl);

    currentSocket.onopen = () => { if (logsContent) logsContent.textContent = ""; };

    currentSocket.onmessage = (event) => {
        if (!logsContent) return;
        const line = event.data;
        const searchInput = document.getElementById("log-search-input");
        const search = searchInput ? searchInput.value.toLowerCase().trim() : "";
        const levelSelect = document.getElementById("log-level-filter");
        const level = levelSelect ? levelSelect.value : "ALL";

        if (search && !line.toLowerCase().includes(search)) return;
        if (level && level !== "ALL" && !line.toUpperCase().includes(level)) return;

        logsContent.textContent += event.data + "\n";
        logsContent.scrollTop = logsContent.scrollHeight;
    };

    currentSocket.onerror = () => {
        if (logsContent) logsContent.textContent += "\n[Eroare de conexiune WebSocket]\n";
    };

    currentSocket.onclose = () => {
        if (logsContent) logsContent.textContent += "\n[Conexiune închisă]\n";
    };
}

function switchToLiveMode(containerId) {
    isLiveMode = true;
    const liveBtn = document.getElementById("live-mode-btn");
    const historyBtn = document.getElementById("history-mode-btn");
    if (liveBtn) liveBtn.classList.add("active-mode");
    if (historyBtn) historyBtn.classList.remove("active-mode");
    connectToLogs(containerId || currentContainerId);
}

function switchToHistoryMode() {
    isLiveMode = false;
    const liveBtn = document.getElementById("live-mode-btn");
    const historyBtn = document.getElementById("history-mode-btn");
    if (historyBtn) historyBtn.classList.add("active-mode");
    if (liveBtn) liveBtn.classList.remove("active-mode");
    if (currentSocket) {
        currentSocket.close();
        currentSocket = null;
    }
    applyFilters();
}

async function applyFilters() {
    const logsContent = document.getElementById("logs-content");
    const levelSelect = document.getElementById("log-level-filter");
    const level = levelSelect ? levelSelect.value : "ALL";
    
    const searchInput = document.getElementById("log-search-input");
    const search = searchInput ? searchInput.value.trim() : "";
    
    const startTime = document.getElementById("log-start-time")?.value;
    const endTime = document.getElementById("log-end-time")?.value;

    const params = new URLSearchParams();
    if (currentContainerId) params.append("container_id", currentContainerId.slice(0, 12));
    if (level && level !== "ALL") params.append("level", level);
    if (search) params.append("search", search);
    if (startTime) params.append("start_time", startTime);
    if (endTime) params.append("end_time", endTime);

    if (logsContent) logsContent.textContent = "Se încarcă...";

    try {
        const response = await fetch(`${API_URL}/logs?${params.toString()}`);
        const data = await response.json();
        const logList = Array.isArray(data) ? data : (data.logs || []);

        if (logList.length === 0) {
            if (logsContent) logsContent.textContent = "Niciun log găsit pentru filtrele selectate.";
            return;
        }

        if (logsContent) {
            logsContent.textContent = logList
                .map(l => typeof l === "string" ? l : `[${l.timestamp}] ${l.level}: ${l.message || l.raw_line}`)
                .join("\n");
        }
    } catch (error) {
        if (logsContent) logsContent.textContent = `Eroare la încărcarea logurilor: ${error.message}`;
    }
}

function exportLogs(format) {
    const levelSelect = document.getElementById("log-level-filter");
    const level = levelSelect ? levelSelect.value : "ALL";
    const searchInput = document.getElementById("log-search-input");
    const search = searchInput ? searchInput.value.trim() : "";
    const startTime = document.getElementById("log-start-time")?.value;
    const endTime = document.getElementById("log-end-time")?.value;

    const params = new URLSearchParams();
    if (currentContainerId) params.append("container_id", currentContainerId.slice(0, 12));
    if (level && level !== "ALL") params.append("level", level);
    if (search) params.append("search", search);
    if (startTime) params.append("start_time", startTime);
    if (endTime) params.append("end_time", endTime);
    params.append("format", format);

    window.open(`${API_URL}/logs/export?${params.toString()}`, "_blank");
}

document.getElementById("apply-filters-btn")?.addEventListener("click", applyFilters);
document.getElementById("live-mode-btn")?.addEventListener("click", () => switchToLiveMode(currentContainerId));
document.getElementById("history-mode-btn")?.addEventListener("click", switchToHistoryMode);
document.getElementById("export-json-btn")?.addEventListener("click", () => exportLogs("json"));
document.getElementById("export-text-btn")?.addEventListener("click", () => exportLogs("text"));

// 6. Administrare Alerte în Modal
function showAlertsModal() {
    hideAllModalBodies();
    document.getElementById("alerts-modal-content")?.classList.remove("hidden");
    openModal();
    fetchAlertEvents();
    fetchRecipients();
}

async function fetchRecipients() {
    const tableBody = document.getElementById("recipients-table-body");
    if (!tableBody) return;

    try {
        const response = await fetch(`${API_URL}/alerts/recipients`);
        if (!response.ok) throw new Error("Eroare la preluarea destinatarilor.");

        const recipients = await response.json();
        tableBody.innerHTML = "";

        if (recipients.length === 0) {
            tableBody.innerHTML = `<tr><td colspan="4" style="padding: 10px; text-align: center;">Niciun destinatar înregistrat.</td></tr>`;
            return;
        }

        recipients.forEach(r => {
            const dateStr = new Date(r.created_at).toLocaleString('ro-RO');
            const row = document.createElement("tr");
            row.style.borderBottom = "1px solid #334155";
            row.innerHTML = `
                <td style="padding: 10px;">${r.id}</td>
                <td style="padding: 10px;">${r.email}</td>
                <td style="padding: 10px;">${dateStr}</td>
                <td style="padding: 10px; text-align: right;">
                    <button onclick="deleteRecipient(${r.id})" style="background: #ef4444; color: white; border: none; padding: 5px 10px; border-radius: 4px; cursor: pointer;">Șterge</button>
                </td>
            `;
            tableBody.appendChild(row);
        });
    } catch (error) {
        console.error("Eroare la incarcare destinatari:", error);
    }
}

async function fetchAlertEvents() {
    const tableBody = document.getElementById("events-table-body");
    if (!tableBody) return;

    try {
        const response = await fetch(`${API_URL}/alerts/events`);
        if (!response.ok) throw new Error("Eroare la preluarea evenimentelor.");

        const events = await response.json();
        tableBody.innerHTML = "";

        if (events.length === 0) {
            tableBody.innerHTML = `<tr><td colspan="4" style="padding: 10px; text-align: center;">Niciun eveniment înregistrat încă.</td></tr>`;
            return;
        }

        const typeColors = {
            unhealthy: "#eab308",
            crashed: "#ef4444",
            restarted: "#38bdf8"
        };

        events.forEach(e => {
            const dateStr = new Date(e.timestamp).toLocaleString('ro-RO');
            const color = typeColors[e.event_type] || "#94a3b8";
            const row = document.createElement("tr");
            row.style.borderBottom = "1px solid #334155";
            row.innerHTML = `
                <td style="padding: 10px;">${e.container_name}</td>
                <td style="padding: 10px; color: ${color}; font-weight: bold; text-transform: uppercase; font-size: 0.8rem;">${e.event_type}</td>
                <td style="padding: 10px; color: #94a3b8; font-size: 0.85rem;">${e.message}</td>
                <td style="padding: 10px; color: #94a3b8; font-size: 0.85rem;">${dateStr}</td>
            `;
            tableBody.appendChild(row);
        });
    } catch (error) {
        console.error("Eroare la incarcare evenimente:", error);
    }
}

const addBtn = document.getElementById("add-recipient-btn");
if (addBtn) {
    addBtn.addEventListener("click", async () => {
        const emailInput = document.getElementById("alert-email-input");
        const alertMsg = document.getElementById("alert-msg");
        const email = emailInput ? emailInput.value.trim() : "";

        if (!email) {
            if (alertMsg) {
                alertMsg.style.color = "#ef4444";
                alertMsg.textContent = "Introduceți o adresă de e-mail!";
            }
            return;
        }

        try {
            const response = await fetch(`${API_URL}/alerts/recipients`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ email: email })
            });

            if (response.ok) {
                if (alertMsg) {
                    alertMsg.style.color = "#22c55e";
                    alertMsg.textContent = "Destinatar adăugat cu succes!";
                }
                if (emailInput) emailInput.value = "";
                fetchRecipients();
            } else {
                const errData = await response.json();
                if (alertMsg) {
                    alertMsg.style.color = "#ef4444";
                    alertMsg.textContent = errData.detail || "Eroare la salvarea destinatarului.";
                }
            }
        } catch (error) {
            if (alertMsg) {
                alertMsg.style.color = "#ef4444";
                alertMsg.textContent = "Eroare de rețea conexiune backend.";
            }
        }
    });
}

async function deleteRecipient(id) {
    if (!confirm("Sigur dorești să ștergi acest destinatar?")) return;

    try {
        const response = await fetch(`${API_URL}/alerts/recipients/${id}`, { method: "DELETE" });
        if (response.ok) {
            fetchRecipients();
        } else {
            alert("Nu s-a putut șterge destinatarul.");
        }
    } catch (error) {
        console.error("Eroare la stergere:", error);
    }
}
window.deleteRecipient = deleteRecipient;