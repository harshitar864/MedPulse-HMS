// Shared UI interactions for MedPulse HMS
document.addEventListener("DOMContentLoaded", () => {
  // 1. Admin Manage Users: toggle Doctor-specific inputs by role
  const roleSelect = document.getElementById("user-role-select");
  const doctorFields = document.getElementById("doctor-only-fields");

  if (roleSelect && doctorFields) {
    const syncDoctorFields = () => {
      const isDoctor = roleSelect.value === "doctor";
      doctorFields.style.display = isDoctor ? "flex" : "none";
      doctorFields.querySelectorAll("input, select").forEach((el) => {
        if (el.name === "license_number") {
          el.required = isDoctor;
        }
      });
    };
    roleSelect.addEventListener("change", syncDoctorFields);
    syncDoctorFields();
  }

  // 2. Responsive mobile navigation toggle
  const navToggle = document.getElementById("nav-toggle");
  const topbarCollapse = document.getElementById("topbar-collapse");
  if (navToggle && topbarCollapse) {
    navToggle.addEventListener("click", () => {
      const isOpen = topbarCollapse.classList.toggle("open");
      navToggle.setAttribute("aria-expanded", String(isOpen));
    });
  }

  // 3. Live client-side table filtering via data-table-filter="<tbody-id>"
  document.querySelectorAll("[data-table-filter]").forEach((input) => {
    const targetId = input.getAttribute("data-table-filter");
    const tbody = document.getElementById(targetId);
    if (!tbody) return;

    input.addEventListener("input", () => {
      const term = input.value.trim().toLowerCase();
      tbody.querySelectorAll("tr").forEach((row) => {
        const text = row.textContent.toLowerCase();
        row.style.display = text.includes(term) ? "" : "none";
      });
    });
  });

  // 4. Confirm prompt for destructive delete buttons
  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      const msg = form.getAttribute("data-confirm") || "Are you sure?";
      if (!window.confirm(msg)) {
        event.preventDefault();
      }
    });
  });
});
