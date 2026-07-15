const API_URL = "http://localhost:8000";

// Rulăm funcția principală imediat ce se încarcă pagina
document.addEventListener("DOMContentLoaded", () => {
    fetchContainers();
});

// 1. Funcția care preia toate containerele din Backend
async function fetchContainers() {
    const listContainer = document.getElementById("containers-list");
    
    try {
        const response = await fetch(`${API_URL}/containers`);
        if (!response.ok) throw new Error("Nu s-au putut încărca datele din backend.");
        
        const containers = await response.json();
        listContainer.innerHTML = ""; // Ștergem mesajul de "Loading"

        if (containers.length === 0) {
            listContainer.innerHTML = "<p class='loading'>Nu s-a găsit niciun container pornit.</p>";
            return;
        }

        // Desenăm fiecare container în parte
        containers.forEach(c => {
            const card = document.createElement("div");
            
            // Stabilim clasa pentru design în funcție de stare (healthy / unhealthy / stopped/exited)
            let statusClass = "exited"; // Default pentru oprit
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
                </div>
                <div>
                    <span class="status-badge ${statusClass}">${c.health}</span>
                </div>
            `;

            // Când dăm click pe un card, cerem detaliile lui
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

    // Afișăm un mesaj temporar de încărcare în panoul de detalii
    detailsSection.classList.remove("hidden");
    detailsContent.innerHTML = "<p>Se încarcă detaliile...</p>";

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

    } catch (error) {
        console.error(error);
        detailsContent.innerHTML = `<p style="color: var(--danger)">Eroare la încărcarea detaliilor: ${error.message}</p>`;
    }
}