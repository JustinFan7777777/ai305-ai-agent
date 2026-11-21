const clubs = [
  {
    name: "Robotics Club",
    category: "Tech",
    description: "Build small robots with other students.",
  },
  {
    name: "Coding Club",
    category: "Tech",
    description: "Learn programming through small projects.",
  },
  {
    name: "Photography Club",
    category: "Arts",
    description: "Explore campus through your camera.",
  },
  {
    name: "Music Club",
    category: "Arts",
    description: "Play music and share your favorite songs.",
  },
  {
    name: "Running Club",
    category: "Sports",
    description: "Join friendly runs around campus.",
  },
  {
    name: "Badminton Club",
    category: "Sports",
    description: "Practice badminton with new partners.",
  },
];

const buttons = document.querySelectorAll(".filter-button");
const count = document.querySelector("#club-count");
const grid = document.querySelector("#club-grid");

function renderCards(category) {
  const visibleClubs = category === "All"
    ? clubs
    : clubs.filter((club) => club.category === category);

  grid.replaceChildren(
    ...visibleClubs.map((club) => {
      const card = document.createElement("article");
      card.className = "club-card";
      card.innerHTML = `
        <h3>${club.name}</h3>
        <span class="club-category">${club.category}</span>
        <p class="club-description">${club.description}</p>
      `;
      return card;
    }),
  );
  count.textContent = `${visibleClubs.length} clubs`;
}

function selectCategory(category) {
  buttons.forEach((button) => {
    const isSelected = button.dataset.category === category;
    button.classList.toggle("is-selected", isSelected);
    button.setAttribute("aria-pressed", String(isSelected));
  });
  renderCards(category);
}

buttons.forEach((button) => {
  button.addEventListener("click", () => {
    selectCategory(button.dataset.category);
  });
});

selectCategory("All");
