// Rastreio Reciclável: melhorias progressivas (o sistema funciona sem JavaScript).
(function () {
  "use strict";
  function lerKg(texto) {
    if (!texto) return NaN;
    var s = String(texto).trim().replace(/\s/g, "");
    if (s.indexOf(",") >= 0) s = s.replace(/\./g, "").replace(",", ".");
    return Number(s);
  }
  function formatarKg(v) {
    return v.toLocaleString("pt-BR", { minimumFractionDigits: 3, maximumFractionDigits: 3 }) + " kg";
  }
  // RF-10: peso líquido exibido em tempo real, com aviso de rejeito acima de PAR-01.
  function iniciarPesoLiquido() {
    var form = document.getElementById("form-lote");
    if (!form) return;
    var bruto = form.querySelector("[data-peso=bruto]");
    var rejeito = form.querySelector("[data-peso=rejeito]");
    var saida = document.querySelector("#peso-liquido output");
    var limite = Number(form.getAttribute("data-par01"));
    function atualizar() {
      var b = lerKg(bruto.value), r = lerKg(rejeito.value);
      if (isNaN(b) || isNaN(r)) { saida.textContent = "—"; return; }
      var texto = formatarKg(b - r);
      if (r > b) texto += " (rejeito maior que o peso bruto)";
      else if (b > 0 && (r * 100) > (limite * b)) texto += " · rejeito de " + (r * 100 / b).toLocaleString("pt-BR", {maximumFractionDigits: 2}) + "%: acima do limite de " + String(limite).replace(".", ",") + "%, o lote não poderá ser submetido";
      saida.textContent = texto;
    }
    bruto.addEventListener("input", atualizar);
    rejeito.addEventListener("input", atualizar);
    atualizar();
  }
  // RF-05: destaca destinatários que não aceitam o material selecionado.
  function iniciarDestinatarios() {
    var material = document.getElementById("f-material_id");
    var dest = document.getElementById("f-destinatario_id");
    if (!material || !dest) return;
    function filtrar() {
      Array.prototype.forEach.call(dest.options, function (op) {
        var lista = op.getAttribute("data-materiais");
        if (lista === null) return;
        var aceita = !material.value || lista.split(",").indexOf(material.value) >= 0;
        op.disabled = !aceita;
        op.textContent = op.textContent.replace(/ \(não aceita este material\)$/, "") + (aceita ? "" : " (não aceita este material)");
      });
    }
    material.addEventListener("change", filtrar);
    filtrar();
  }
  document.addEventListener("DOMContentLoaded", function () { iniciarPesoLiquido(); iniciarDestinatarios(); });
})();
