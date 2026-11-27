"""Exceções de domínio. As mensagens são exibidas ao usuário e devem dizer o que corrigir (RNF-05)."""


class ErroNegocio(Exception):
    """Violação de regra de negócio ou de validação. `campo` indica o campo a corrigir, quando houver."""

    def __init__(self, mensagem, campo=None, regra=None):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.campo = campo
        self.regra = regra


class ErroValidacao(ErroNegocio):
    """Vários erros de formulário de uma vez: dict campo -> mensagem."""

    def __init__(self, erros):
        self.erros = dict(erros)
        super().__init__("; ".join(self.erros.values()))


class AcessoNegado(Exception):
    """Acesso a recurso não permitido (RF-02, HTTP 403)."""

    def __init__(self, mensagem="Você não tem permissão para acessar este recurso."):
        super().__init__(mensagem)
        self.mensagem = mensagem


class NaoEncontrado(Exception):
    def __init__(self, mensagem="Registro não encontrado."):
        super().__init__(mensagem)
        self.mensagem = mensagem
