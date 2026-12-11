// Interactive readmission prediction form enhancements (auto-fill & AJAX preview)
document.addEventListener("DOMContentLoaded", () => {
  const patientSelect = document.getElementById("predict-patient-select");
  const asyncBtn = document.getElementById("async-predict-btn");
  const outputDiv = document.getElementById("prediction-output");
  const recordsDataEl = document.getElementById("latest-records-data");
  let latestRecordsMap = {};
  if (recordsDataEl) {
    try {
      latestRecordsMap = JSON.parse(recordsDataEl.textContent || "{}");
    } catch (_) {
      latestRecordsMap = {};
    }
  }

  const syncFromSelectedPatient = () => {
    if (!patientSelect) return;
    const opt = patientSelect.options[patientSelect.selectedIndex];
    const saveCheckbox = document.getElementById("pred-save");
    if (!opt || !opt.value) {
      if (saveCheckbox) saveCheckbox.checked = false;
      return;
    }

    const age = opt.getAttribute("data-age");
    const gender = opt.getAttribute("data-gender");
    const chronic = opt.getAttribute("data-chronic");

    if (age) document.getElementById("pred-age").value = age;
    if (gender) document.getElementById("pred-gender").value = gender;
    if (chronic) document.getElementById("pred-chronic").value = chronic;
    if (saveCheckbox) saveCheckbox.checked = true;

    const latest = latestRecordsMap[String(opt.value)];
    if (latest) {
      if (latest.length_of_stay_days) document.getElementById("pred-los").value = latest.length_of_stay_days;
      if (latest.num_lab_procedures !== undefined) document.getElementById("pred-labs").value = latest.num_lab_procedures;
      if (latest.num_medications) document.getElementById("pred-meds").value = latest.num_medications;
      if (latest.prior_inpatient_visits !== undefined) document.getElementById("pred-prior").value = latest.prior_inpatient_visits;
      if (latest.department) document.getElementById("pred-dept").value = latest.department;
      if (latest.discharge_disposition) document.getElementById("pred-disp").value = latest.discharge_disposition;
    }
  };

  if (patientSelect) {
    patientSelect.addEventListener("change", syncFromSelectedPatient);
    if (patientSelect.value) {
      syncFromSelectedPatient();
    }
  }

  if (asyncBtn && outputDiv) {
    asyncBtn.addEventListener("click", async () => {
      const payload = {
        patient_id: patientSelect ? patientSelect.value || null : null,
        age: Number(document.getElementById("pred-age").value),
        gender: document.getElementById("pred-gender").value,
        department: document.getElementById("pred-dept").value,
        discharge_disposition: document.getElementById("pred-disp").value,
        length_of_stay_days: Number(document.getElementById("pred-los").value),
        num_lab_procedures: Number(document.getElementById("pred-labs").value),
        num_medications: Number(document.getElementById("pred-meds").value),
        prior_inpatient_visits: Number(document.getElementById("pred-prior").value),
        chronic_conditions_count: Number(document.getElementById("pred-chronic").value),
        save_to_record: false,
      };

      asyncBtn.disabled = true;
      asyncBtn.textContent = "Predicting...";

      try {
        const csrfToken = document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";
        const res = await fetch("/doctor/api/predict", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfToken,
          },
          body: JSON.stringify(payload),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          throw new Error(data.error || "Prediction request failed.");
        }
        const levelClass = `risk-${String(data.risk_level || "low").toLowerCase()}`;

        outputDiv.innerHTML = "";

        const banner = document.createElement("div");
        banner.className = `risk-banner ${levelClass}`;
        const label = document.createElement("span");
        label.className = "risk-label";
        label.textContent = "30-Day Readmission Risk";
        const score = document.createElement("strong");
        score.className = "risk-score";
        score.textContent = `${data.risk_percentage}% (${data.risk_level})`;
        banner.append(label, score);

        const heading = document.createElement("h3");
        heading.textContent = "Key Contributing Factors";
        const list = document.createElement("ul");
        list.className = "bullet-list";
        (data.top_factors || []).forEach((f) => {
          const li = document.createElement("li");
          li.textContent = f;
          list.appendChild(li);
        });

        const meta = document.createElement("p");
        meta.className = "small muted mt-2";
        meta.textContent = `Model: ${data.model_version}`;

        const disclaimer = document.createElement("div");
        disclaimer.className = "alert alert-info mt-2";
        disclaimer.textContent = `${data.disclaimer} (Preview only — not saved to patient chart.)`;

        outputDiv.append(banner, heading, list, meta, disclaimer);
      } catch (err) {
        outputDiv.innerHTML = `<div class="alert alert-danger">${err.message}</div>`;
      } finally {
        asyncBtn.disabled = false;
        asyncBtn.textContent = "Preview Only (AJAX)";
      }
    });
  }
});
