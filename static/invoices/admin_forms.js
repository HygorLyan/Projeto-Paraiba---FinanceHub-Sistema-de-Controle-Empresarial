(function () {
  const forms = Array.from(document.querySelectorAll("[data-admin-form]"));
  if (!forms.length) return;

  function digitsOnly(value) {
    return String(value || "").replace(/\D/g, "");
  }

  function formatMoney(value) {
    let digits = digitsOnly(value);
    if (!digits) return "";
    digits = digits.slice(0, 14);
    const cents = digits.slice(-2).padStart(2, "0");
    const reais = (digits.slice(0, -2) || "0").replace(/^0+(?=\d)/, "");
    const formattedReais = reais.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
    return `R$ ${formattedReais},${cents}`;
  }

  function formatCpf(value) {
    const digits = digitsOnly(value).slice(0, 11);
    return digits
      .replace(/^(\d{3})(\d)/, "$1.$2")
      .replace(/^(\d{3})\.(\d{3})(\d)/, "$1.$2.$3")
      .replace(/^(\d{3})\.(\d{3})\.(\d{3})(\d)/, "$1.$2.$3-$4");
  }

  function formatCnpj(value) {
    const chars = String(value || "").replace(/[^0-9A-Za-z]/g, "").toUpperCase().slice(0, 14);
    if (chars.length <= 2) return chars;
    if (chars.length <= 5) return `${chars.slice(0, 2)}.${chars.slice(2)}`;
    if (chars.length <= 8) return `${chars.slice(0, 2)}.${chars.slice(2, 5)}.${chars.slice(5)}`;
    if (chars.length <= 12) return `${chars.slice(0, 2)}.${chars.slice(2, 5)}.${chars.slice(5, 8)}/${chars.slice(8)}`;
    return `${chars.slice(0, 2)}.${chars.slice(2, 5)}.${chars.slice(5, 8)}/${chars.slice(8, 12)}-${chars.slice(12)}`;
  }

  function formatAlnum(value) {
    return String(value || "").replace(/[^0-9A-Za-z]/g, "").toUpperCase();
  }

  function formatCep(value) {
    const digits = digitsOnly(value).slice(0, 8);
    return digits.replace(/^(\d{5})(\d)/, "$1-$2");
  }

  function formatPhone(value) {
    const digits = digitsOnly(value).slice(0, 11);
    if (digits.length <= 10) {
      return digits
        .replace(/^(\d{2})(\d)/, "($1) $2")
        .replace(/^(\(\d{2}\)\s\d{4})(\d)/, "$1-$2");
    }
    return digits
      .replace(/^(\d{2})(\d)/, "($1) $2")
      .replace(/^(\(\d{2}\)\s\d{5})(\d)/, "$1-$2");
  }

  function applyMask(field) {
    const mask = field.dataset.mask;
    if (!mask) return;
    let next = field.value;
    if (mask === "money") next = formatMoney(next);
    if (mask === "cpf") next = formatCpf(next);
    if (mask === "cnpj") next = formatCnpj(next);
    if (mask === "cep") next = formatCep(next);
    if (mask === "phone") next = formatPhone(next);
    if (mask === "alnum") next = formatAlnum(next);
    if (mask === "digits") next = digitsOnly(next);
    field.value = next;
  }

  forms.forEach((form) => {
    const submitButton = form.querySelector("[data-submit-button]") || form.querySelector("button[type='submit']");
    const moneyInputs = Array.from(form.querySelectorAll("[data-money-input]"));
    const maskedInputs = Array.from(form.querySelectorAll("[data-mask]"));
    const classificationInputs = Array.from(form.querySelectorAll("input[name='classificacoes']"));
    const summary = form.querySelector("[data-classification-summary]");
    const groupNodes = Array.from(form.querySelectorAll("[data-classification-group]"));

    function hasClassification() {
      return classificationInputs.some((input) => input.checked);
    }

    function updateClassificationUI() {
      const selectedCount = classificationInputs.filter((input) => input.checked).length;
      if (summary) {
        summary.textContent = `${selectedCount} classificacao(oes) selecionada(s).`;
      }
      groupNodes.forEach((group) => {
        const groupInputs = Array.from(group.querySelectorAll("input[name='classificacoes']"));
        const groupCount = groupInputs.filter((input) => input.checked).length;
        const counter = group.querySelector("[data-classification-group-count]");
        if (counter) {
          counter.textContent = String(groupCount);
        }
      });
      form.querySelectorAll("[data-classification-option]").forEach((option) => {
        const input = option.querySelector("input[name='classificacoes']");
        option.classList.toggle("is-selected", Boolean(input && input.checked));
      });
      const message = hasClassification() ? "" : "Selecione ao menos uma classificacao.";
      classificationInputs.forEach((input, index) => {
        input.setCustomValidity(index === 0 ? message : "");
      });
    }

    function updateSubmitState() {
      updateClassificationUI();
      if (submitButton) {
        submitButton.disabled = !form.checkValidity() || (classificationInputs.length > 0 && !hasClassification());
      }
    }

    moneyInputs.forEach((input) => {
      input.value = formatMoney(input.value);
      input.addEventListener("input", () => {
        input.value = formatMoney(input.value);
        updateSubmitState();
      });
      input.addEventListener("blur", () => {
        input.value = formatMoney(input.value);
        updateSubmitState();
      });
    });

    maskedInputs.forEach((input) => {
      if (input.dataset.mask !== "money") {
        input.addEventListener("input", () => {
          applyMask(input);
          updateSubmitState();
        });
        input.addEventListener("blur", () => {
          applyMask(input);
          updateSubmitState();
        });
        applyMask(input);
      }
    });

    classificationInputs.forEach((input) => input.addEventListener("change", updateSubmitState));
    form.querySelectorAll("input, select, textarea").forEach((field) => {
      field.addEventListener("input", updateSubmitState);
      field.addEventListener("change", updateSubmitState);
    });
    form.addEventListener("submit", (event) => {
      updateSubmitState();
      if (!form.checkValidity() || (classificationInputs.length > 0 && !hasClassification())) {
        event.preventDefault();
        form.reportValidity();
      }
    });

    updateSubmitState();
  });
})();
