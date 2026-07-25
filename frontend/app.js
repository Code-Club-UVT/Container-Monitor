const API_URL = "http://localhost:8000";

// Rulăm funcția principală imediat ce se încarcă pagina
document.addEventListener("DOMContentLoaded", () => {
    fetchContainers();
    setInterval(fetchContainers, 10000);
});

let currentSocket = null;

// 1. Funcția care preia toate containerele din Backend
async function fetchContainers() {
    const listContainer = document.getElementById("containers-list");
    
    try {
        const response = await fetch(`${API_URL}/containers`);
        if (!response.ok) throw new Error("Nu s-au putut încărca datele din backend.");
        
        const containers = await response.json();
        listContainer.innerHTML = ""; 

        if (containers.length === 0) {
            listContainer.innerHTML = "<p class='loading'>Nu s-a găsit niciun container pornit.</p>";
            return;
        }

        // Desenăm fiecare container în parte
        containers.forEach(c => {
            const card = document.createElement("div");
            
            // Stabilim clasa pentru design în funcție de stare (healthy / unhealthy / stopped/exited)
            let statusClass = "exited"; 
            let healthText = c.health.toLowerCase();

            if (c.status.toLowerCase() === "running") {
                if (healthText.includes("unhealthy")) {
                    statusClass = "unhealthy";
                } else {
                    statusClass = "healthy";
                }
            }

            card.className = `container-card ${statusClass}`;
            card.innerHTML = `
                <div class="info-group">
                    <h3>${c.name}</h3>
                    <p><strong>Imagine:</strong> ${c.image.join(", ") || "Nicio etichetă"}</p>
                    <p><strong>Status:</strong> ${c.status}</p>
                    ${c.status.toLowerCase() === "running" ? `
                        <p><strong>CPU:</strong> ${c.cpu_percent}% &nbsp; <strong>RAM:</strong> ${c.memory_mb} MB</p>
                        `:""}
                </div>
                <div>
                    <span class="status-badge ${statusClass}">${c.health}</span>
                </div>
            `;

            
            card.addEventListener("click", () => fetchContainerDetails(c.id));
            listContainer.appendChild(card);
        });

    } catch (error) {
        console.error(error);
        listContainer.innerHTML = `<p class="loading" style="color: var(--danger)">Eroare de conexiune la API: ${error.message}</p>`;
    }
}

// 2. Funcția care preia detaliile unui singur container (la click)
async function fetchContainerDetails(containerId) {
    const detailsSection = document.getElementById("details-section");
    const detailsContent = document.getElementById("container-details-content");

  
    detailsSection.classList.remove("hidden");
    detailsContent.innerHTML = "<p>Se încarcă detaliile...</p>";

    const logsSection = document.getElementById("logs-section");
    const logsContent = document.getElementById("logs-content");
    logsSection.classList.add("hidden");
    logsContent.textContent = "";
    if (currentSocket) {
        currentSocket.close();
        currentSocket = null;
    }

    try {
        const response = await fetch(`${API_URL}/containers/${containerId}`);
        if (!response.ok) throw new Error("Nu s-au putut prelua detaliile containerului.");

        const data = await response.json();

        // Formatăm rețeaua, volumele și variabilele de mediu pentru a fi ușor de citit
        const envVarsHtml = data.env_vars.length > 0 
            ? `<pre>${data.env_vars.join("\n")}</pre>` 
            : "<em>Fără variabile de mediu configurate</em>";

        const networksHtml = Object.keys(data.networks).length > 0
            ? `<pre>${JSON.stringify(data.networks, null, 2)}</pre>`
            : "<em>Nicio rețea detectată</em>";

        const portsHtml = Object.keys(data.ports).length > 0
            ? `<pre>${JSON.stringify(data.ports, null, 2)}</pre>`
            : "<em>Fără porturi expuse</em>";

        const volumesHtml = data.volumes.length > 0
            ? `<pre>${JSON.stringify(data.volumes, null, 2)}</pre>`
            : "<em>Fără volume montate</em>";

        // Desenăm datele detaliate în HTML
        detailsContent.innerHTML = `
            <div class="detail-block">
                <strong>ID Container</strong>
                <p style="font-family: monospace; background: #0f172a; padding: 5px; border-radius: 4px;">${data.id}</p>
            </div>
            <div class="detail-block">
                <button id="view-logs-btn">Vezi Logs Live</button>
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

        document.getElementById("view-logs-btn").addEventListener("click", () => {
            currentContainerId = data.id;
            switchToLiveMode(data.id);
});

    } catch (error) {
        console.error(error);
        detailsContent.innerHTML = `<p style="color: var(--danger)">Eroare la încărcarea detaliilor: ${error.message}</p>`;
    }
}


function connectToLogs(containerId) {
    const logsSection = document.getElementById("logs-section");
    const logsContent = document.getElementById("logs-content");

    if (currentSocket) {
        currentSocket.close();
    }

    logsSection.classList.remove("hidden");
    logsContent.textContent = "Conectare...\n";

    const wsUrl = `ws://localhost:8000/ws/logs/${containerId}`;
    currentSocket = new WebSocket(wsUrl);

    currentSocket.onopen = () => {
        logsContent.textContent = "";
    }

    currentSocket.onmessage = (event) => {
        const line = event.data;
        const search = document.getElementById("log-search-input").value.toLowerCase();
        const level = document.getElementById("log-level-filter").value;

        if (search && !line.toLowerCase().includes(search)) return;
        if (level && !line.toUpperCase().includes(level)) return;

        logsContent.textContent += event.data + "\n";
        logsContent.scrollTop = logsContent.scrollHeight;
    }

    currentSocket.onerror = (error) => {
        logsContent.textContent += "\n[Eroare de conexiune WebSocket]\n";
    };

    currentSocket.onclose = () => {
        logsContent.textContent += "\n[Conexiune închisă]\n";
    };
}

function showDetailsView() {
    document.getElementById("logs-section").classList.add("hidden");
    document.getElementById("details-section").classList.remove("hidden");
}

let currentContainerId = null;
let isLiveMode = true;

function showDetailsView() {
    document.getElementById("logs-section").classList.add("hidden");
    document.getElementById("details-section").classList.remove("hidden");
}

function switchToLiveMode(containerId) {
    isLiveMode = true;
    document.getElementById("live-mode-btn").classList.add("active-mode");
    document.getElementById("history-mode-btn").classList.remove("active-mode");
    connectToLogs(containerId);
}

function switchToHistoryMode() {
    isLiveMode = false;
    document.getElementById("history-mode-btn").classList.add("active-mode");
    document.getElementById("live-mode-btn").classList.remove("active-mode");
    if (currentSocket) {
        currentSocket.close();
        currentSocket = null;
    }
    applyFilters();
}

async function applyFilters() {
    const logsContent = document.getElementById("logs-content");
    const level = document.getElementById("log-level-filter").value;
    const search = document.getElementById("log-search-input").value;
    const startTime = document.getElementById("log-start-time").value;
    const endTime = document.getElementById("log-end-time").value;

    const params = new URLSearchParams();
    if (currentContainerId) params.append("container_id", currentContainerId.slice(0, 12));
    if (level) params.append("level", level);
    if (search) params.append("search", search);
    if (startTime) params.append("start_time", startTime);
    if (endTime) params.append("end_time", endTime);

    logsContent.textContent = "Se încarcă...";

    try {
        const response = await fetch(`${API_URL}/logs?${params.toString()}`);
        const data = await response.json();

        if (data.logs.length === 0) {
            logsContent.textContent = "Niciun log găsit pentru filtrele selectate.";
            return;
        }

        logsContent.textContent = data.logs
            .map(l => `[${l.timestamp}] ${l.level}: ${l.message}`)
            .join("\n");
    } catch (error) {
        logsContent.textContent = `Eroare la încărcarea logurilor: ${error.message}`;
    }
}

function exportLogs(format) {
    const level = document.getElementById("log-level-filter").value;
    const search = document.getElementById("log-search-input").value;
    const startTime = document.getElementById("log-start-time").value;
    const endTime = document.getElementById("log-end-time").value;

    const params = new URLSearchParams();
    if (currentContainerId) params.append("container_id", currentContainerId.slice(0, 12));
    if (level) params.append("level", level);
    if (search) params.append("search", search);
    if (startTime) params.append("start_time", startTime);
    if (endTime) params.append("end_time", endTime);
    params.append("format", format);

    window.open(`${API_URL}/logs/export?${params.toString()}`, "_blank");
}

document.getElementById("apply-filters-btn").addEventListener("click", applyFilters);
document.getElementById("live-mode-btn").addEventListener("click", () => switchToLiveMode(currentContainerId));
document.getElementById("history-mode-btn").addEventListener("click", switchToHistoryMode);
document.getElementById("export-json-btn").addEventListener("click", () => exportLogs("json"));
document.getElementById("export-text-btn").addEventListener("click", () => exportLogs("text"));