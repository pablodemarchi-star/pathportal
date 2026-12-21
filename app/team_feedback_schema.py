"""Questionnaire content and field ownership from Feedback.docx (2026)."""
import json

SCALE = json.loads(r'''[
  {
    "value": "consolidated",
    "label": "Consolidado",
    "description": "Se sostiene con autonomía y evidencia consistente."
  },
  {
    "value": "developing",
    "label": "En desarrollo",
    "description": "Hay avances, con situaciones que requieren más consistencia."
  },
  {
    "value": "priority",
    "label": "Prioridad de mejora",
    "description": "Necesita un cambio concreto y seguimiento cercano."
  },
  {
    "value": "no_evidence",
    "label": "Sin evidencia",
    "description": "Reunir ejemplos antes de concluir."
  },
  {
    "value": "not_applicable",
    "label": "No aplica",
    "description": "Responsabilidad fuera del alcance del rol."
  }
]''')

SECTIONS = json.loads(r'''[
  {
    "key": "balance",
    "title": "Balance y objetivos logrados",
    "fields": [
      {
        "key": "goals",
        "label": "Objetivos y logros del año",
        "side": "ADMIN",
        "kind": "rows",
        "required": true,
        "min_rows": 1,
        "max_rows": 50,
        "columns": [
          {
            "key": "objective",
            "label": "Objetivo o logro del año"
          },
          {
            "key": "evidence",
            "label": "Resultado y evidencia"
          },
          {
            "key": "adjustment",
            "label": "Qué conviene sostener o ajustar"
          }
        ]
      },
      {
        "key": "obstacles",
        "label": "¿Qué obstáculo, recurso o decisión de Dirección influyó en el resultado?",
        "side": "ADMIN",
        "kind": "text"
      }
    ],
    "description": "¿De qué logros estás más satisfecha? ¿Qué mejoró para las instituciones gracias a tu gestión? ¿Qué objetivo quedó pendiente y qué lo dificultó?"
  },
  {
    "key": "client",
    "title": "Experiencia y seguimiento del cliente",
    "fields": [
      {
        "key": "client_care",
        "label": "Trato, información y defensa de sus intereses",
        "side": "BOTH",
        "kind": "rating",
        "required": true,
        "description": "Resultado esperado. La institución encuentra en la responsable administrativa una aliada: recibe información verificada, clara y oportuna, comprende qué debe hacer y se siente acompañada hasta la resolución.",
        "bullets": [
          "Representa al cliente dentro del equipo: explica su necesidad, el impacto y las alternativas; busca equilibrio con criterios académicos, operativos y económicos.",
          "Comunica con precisión: confirma fechas, requisitos y condiciones; distingue lo confirmado de lo pendiente y establece cuándo dará una actualización.",
          "Cuida el vínculo: escucha, mantiene un tono cercano y profesional y, ante un límite real, explica el motivo y ofrece una alternativa viable."
        ],
        "note": {
          "key": "client_care_note",
          "label": "Fortaleza a sostener / ajuste necesario",
          "side": "MANAGEMENT",
          "kind": "text"
        },
        "extra": null
      },
      {
        "key": "client_followup",
        "label": "Seguimiento de instituciones y contactos que se enfrían",
        "side": "BOTH",
        "kind": "rating",
        "required": true,
        "description": "Resultado esperado. Mantiene visibilidad de las instituciones activas, las conversaciones pendientes y quienes dejaron de escribir o participar; retoma el contacto con un motivo útil y registra el resultado.",
        "bullets": [
          "Diferencia un caso resuelto, una espera acordada, un contacto sin respuesta y una institución que se alejó; verifica el motivo antes de suponer desinterés.",
          "Registra último contacto, necesidad, próximo paso, responsable y fecha. Ajusta la frecuencia al contexto y respeta la preferencia de contacto de cada institución.",
          "Detecta señales de insatisfacción o desvinculación y actúa antes de que el vínculo se deteriore."
        ],
        "note": {
          "key": "client_followup_note",
          "label": "Acuerdo de mejora: registro, frecuencia y responsable",
          "side": "MANAGEMENT",
          "kind": "text"
        },
        "extra": null
      }
    ]
  },
  {
    "key": "events",
    "title": "Eventos, disponibilidad y cierre",
    "fields": [
      {
        "key": "participation",
        "label": "Participación y respuesta ante situaciones importantes",
        "side": "BOTH",
        "kind": "rating",
        "required": true,
        "description": "Resultado esperado. Participa en los eventos priorizados para su rol y responde activamente ante reprogramaciones o situaciones relevantes: comprende el impacto, comunica sus posibilidades y ayuda a construir una solución.",
        "bullets": [],
        "note": {
          "key": "participation_note",
          "label": "Situación, respuesta e impacto / cambio esperado",
          "side": "MANAGEMENT",
          "kind": "text"
        },
        "extra": null
      },
      {
        "key": "closure",
        "label": "Flexibilidad y responsabilidad por el cierre",
        "side": "BOTH",
        "kind": "rating",
        "required": true,
        "description": "Resultado esperado. Anticipa los procesos que necesitan cierre o cobertura especial y acuerda cómo sostenerlos. Antes de terminar la jornada, cada asunto crítico tiene una resolución o una continuidad concreta y conocida.",
        "bullets": [],
        "note": {
          "key": "closure_note",
          "label": "Ejemplo / acuerdo para que no queden cabos sueltos",
          "side": "MANAGEMENT",
          "kind": "text"
        },
        "extra": "Para conversar: ¿Qué proceso quedó abierto al finalizar la jornada? ¿Cuándo se detectó? ¿Qué se podría haber anticipado y qué apoyo hacía falta?"
      }
    ]
  },
  {
    "key": "executive",
    "title": "Criterio ejecutivo y autonomía",
    "fields": [
      {
        "key": "executive_judgement",
        "label": "Resolver, coordinar o elevar",
        "side": "BOTH",
        "kind": "rating",
        "required": true,
        "description": "",
        "bullets": [
          "Revisa Sinapsis, registros, mensajes y antecedentes antes de consultar; identifica el problema real y sus efectos en otros procesos.",
          "Distingue urgencia e importancia, evalúa alternativas y decide lo que está dentro de su alcance.",
          "Eleva lo necesario a tiempo, con una propuesta; mantiene informados a los involucrados y verifica el cierre.",
          "Documenta el criterio y transforma problemas repetidos en propuestas de mejora."
        ],
        "note": {
          "key": "executive_note",
          "label": "Caso, criterio aplicado y resultado / mejora de criterio necesaria",
          "side": "MANAGEMENT",
          "kind": "text"
        },
        "extra": null
      }
    ],
    "description": "El marco prioriza el vínculo con el cliente, el impacto en otras instituciones, las fechas, la imagen institucional y la comodidad interna, en ese orden. Cada decisión debe considerar el conjunto y sostener el funcionamiento de Path.",
    "decisions": [
      {
        "title": "Resolver",
        "when": "Casos cotidianos, ajustes operativos y situaciones con antecedentes aplicables, dentro de sus atribuciones.",
        "expectation": "Verificar, decidir, comunicar, documentar y dar seguimiento hasta el cierre."
      },
      {
        "title": "Coordinar",
        "when": "Se necesita información o una acción de otra área para completar la solución.",
        "expectation": "Definir qué hace cada persona, para cuándo y quién confirma el cierre."
      },
      {
        "title": "Elevar",
        "when": "Problemas repetidos que requieren cambiar el sistema; conflictos que afectan el vínculo con una institución; desgaste de vínculos importantes o riesgos reputacionales. También decisiones fuera de su autorización.",
        "expectation": "Presentar hechos verificados, impacto, alternativas y recomendación; pedir una decisión concreta y dar continuidad al caso."
      }
    ]
  },
  {
    "key": "organisation",
    "title": "Organización y actitud profesional",
    "fields": [
      {
        "key": "accuracy",
        "label": "Precisión y trazabilidad",
        "side": "BOTH",
        "kind": "rating",
        "required": true,
        "description": "Sinapsis y registros reflejan datos, estados, cambios y acuerdos vigentes. Hay controles antes de comunicar o cerrar y otra persona puede reconstruir el caso.",
        "bullets": [],
        "note": null,
        "extra": null
      },
      {
        "key": "communication",
        "label": "Comunicación administrativa",
        "side": "BOTH",
        "kind": "rating",
        "required": true,
        "description": "Mensajes claros sobre requisitos y plazos. Distingue, por ejemplo, fecha límite para cargar una factura y fecha de pago; explicita pasos previos cuando corresponden.",
        "bullets": [],
        "note": null,
        "extra": null
      },
      {
        "key": "organisation",
        "label": "Organización del departamento",
        "side": "BOTH",
        "kind": "rating",
        "required": true,
        "description": "Prioriza, prevé picos y ausencias, mantiene pendientes visibles y propone mejoras.",
        "bullets": [],
        "note": null,
        "extra": null
      },
      {
        "key": "organisation_note",
        "label": "Fortaleza principal y una mejora operativa con impacto concreto",
        "side": "MANAGEMENT",
        "kind": "text"
      },
      {
        "key": "accountability",
        "label": "Responsabilidad, colaboración y recepción del feedback",
        "side": "BOTH",
        "kind": "rating",
        "required": true,
        "description": "",
        "bullets": [
          "Se hace cargo: reconoce errores, informa su impacto, propone cómo corregirlos y documenta el aprendizaje.",
          "Colabora: plantea desacuerdos con fundamentos, escucha las prioridades de otras áreas y busca una solución compartida.",
          "Actúa sobre el feedback: pide ejemplos si hacen falta, aporta contexto, acuerda cambios y muestra su aplicación.",
          "Cuida la comunicación externa: informa con honestidad, explica restricciones reales y mantiene un trato profesional, sin trasladar culpas o discusiones internas al cliente."
        ],
        "note": {
          "key": "accountability_note",
          "label": "Situación observada, conducta, impacto y respuesta de la responsable",
          "side": "MANAGEMENT",
          "kind": "text"
        },
        "extra": null
      }
    ]
  },
  {
    "key": "voice",
    "title": "Tu feedback para MANAGEMENT",
    "fields": [
      {
        "key": "management_support",
        "label": "Apoyo solicitado y compromiso concreto de Dirección",
        "side": "ADMIN",
        "kind": "text",
        "description": "¿Qué necesitás que Dirección sostenga o cambie para gestionar mejor? ¿Qué decisión, recurso o definición te daría más autonomía?"
      },
      {
        "key": "additional_comments",
        "label": "Comentarios, necesidades u opiniones adicionales",
        "side": "ADMIN",
        "kind": "text",
        "description": "Incluí aquello que no haya sido mencionado en las secciones anteriores."
      }
    ]
  },
  {
    "key": "plan",
    "title": "Plan de mejora para el siguiente año",
    "fields": [
      {
        "key": "priorities",
        "label": "Prioridades de mejora",
        "side": "MANAGEMENT",
        "kind": "rows",
        "max_rows": 3,
        "columns": [
          {
            "key": "objective",
            "label": "Objetivo / cambio esperado"
          },
          {
            "key": "action",
            "label": "Acción concreta y responsable"
          },
          {
            "key": "indicator",
            "label": "Indicador, punto de partida y meta"
          },
          {
            "key": "support",
            "label": "Apoyo de Dirección / otra área"
          }
        ]
      }
    ],
    "description": "Elegir hasta tres prioridades para el primer período de implementación. Cada una debe indicar qué va a cambiar, cómo se comprobará y qué apoyo necesita. Completar las metas a partir de un punto de partida real."
  },
  {
    "key": "agreements",
    "title": "Acuerdos y seguimiento",
    "fields": [
      {
        "key": "exceptional_agreement",
        "label": "Situaciones excepcionales",
        "side": "MANAGEMENT",
        "kind": "text",
        "description": "Qué requiere intervención fuera del horario habitual y quién fija la prioridad. Convertir las expectativas de disponibilidad y autonomía en acuerdos que ambas partes puedan cumplir."
      },
      {
        "key": "shared_strength",
        "label": "Principal logro que reconocemos / fortaleza que queremos sostener",
        "side": "MANAGEMENT",
        "kind": "text"
      },
      {
        "key": "shared_change",
        "label": "Cambio acordado / punto pendiente",
        "side": "MANAGEMENT",
        "kind": "text"
      },
      {
        "key": "first_review",
        "label": "Primera revisión",
        "side": "MANAGEMENT",
        "kind": "date",
        "suggested_month": "julio"
      },
      {
        "key": "final_review",
        "label": "Balance final",
        "side": "MANAGEMENT",
        "kind": "date",
        "suggested_month": "diciembre"
      }
    ]
  }
]''')
