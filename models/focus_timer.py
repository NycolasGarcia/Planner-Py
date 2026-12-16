from sqlalchemy import Boolean, Column, DateTime, Integer, String

from db.base import Base


class FocusTimer(Base):
    # Pomodoro em 3 linhas fixas, uma por fase ('trabalho', 'curto',
    # 'longo'), criadas no init_db. Só uma fica ativa por vez; o tempo
    # restante é calculado (duração em Settings - tempo desde iniciado_em),
    # nunca gravado a cada segundo. Por estar no banco, fechar e reabrir
    # o app mantém o timer certo. Ver routes/focus.py.
    __tablename__ = "focus_timers"

    tipo = Column(String, primary_key=True)
    ativo = Column(Boolean, nullable=False, default=False)
    # UTC sem fuso. Vazio = fase pronta, esperando o clique pra começar.
    iniciado_em = Column(DateTime, nullable=True)
    # Preenchido enquanto pausado; ao retomar, iniciado_em anda pra frente
    # o tempo parado e isto volta a vazio.
    pausado_em = Column(DateTime, nullable=True)
    # Só usado na linha 'trabalho': trabalhos concluídos no ciclo atual,
    # decide se o próximo descanso é curto ou longo (foco.repeticoes).
    ciclos = Column(Integer, nullable=False, default=0)
