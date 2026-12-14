# Stampedia — A Cabinet of Small Worlds

**From Data to Experience: Transforming a Stamp Archive into an Interactive Scrapbook**

🌐 **Live Application:** [https://sophiablackk.github.io/stampedia3/](https://sophiablackk.github.io/stampedia3/)

---

## 📖 Project Overview

**Stampedia** is a Track 1 interactive data storytelling application that transforms dispersed philatelic records into a tactile, book-inspired digital scrapbook and analytical archive. Built as a capstone project, the platform bridges quantitative postal telemetry with visual literacy—inviting visitors to explore **4,403 cataloged stamp records across 18 issuing regions (2000–2026)** through both serendipitous spatial discovery and structured editorial reading.

### Key Experience Pillars
1. **3D Spatial Orb Homepage (`#orbHome`)**: An open-ended discovery canvas projecting reusable stamp tiles in spherical 3D coordinates using JavaScript perspective math and `requestAnimationFrame()`, enabling drag-to-rotate exploration alongside a two-collection switch (*Collection by Us* vs. *Collection by You*).
2. **Tactile Hardcover Book Interface**: A double-page spread layout with CSS 3D page-turning physics, deckled paper edges, central gutter shadows, and bound vellum index tabs (`Daily Picks`, `Stamp Museum`, `Archive Analytics`, `My Stamps`, `Postal Authorities`, `Stamp Trend`, `Stamp Class`, and `Stamp Atelier`).
3. **Quantitative Archive Dashboard**: Interactive SVG visualizations featuring KPI stamp cards, a theme breakdown donut chart, a Region × Class heatmap, a HKD-normalized denomination dot plot, a historical timeline, and country-specific postal field notes (such as the Hong Kong Postal Authority dossier).
4. **Visual Literacy & Optical Loupe (`Stamp Class`)**: An interactive primer teaching visitors how to read and appreciate stamps across **5 anatomical elements** (*Image, Denomination, Perforation, Country Name, Paper & Print*) and **15 visual connoisseurship angles** (*Form & Rhythm, Space & Narrative, Artistic Style, Portraiture*) guided by a coordinate-driven circular focus loupe.
5. **Personal Scrapbook & Custom Atelier**: Users can curate their own collection, write field diary notes, and mint custom-designed stamps onto archival paper.

---

## 🗂️ Repository Structure

```text
stampedia3/
├── index.html                    # Main self-contained interactive web application
├── assets/                       # Scrapbook textures, washi tape graphics, and visual references
├── data/                         # Cleaned and standardized JSON philatelic dataset
├── scripts/
│   ├── batch_fetch_stamps.py     # API data collection script (Colnect philatelic records)
│   └── cleanstamps.py            # Data cleaning, currency normalization, and theme classification
└── README.md                     # Project documentation and team contributions
