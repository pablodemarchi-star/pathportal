(() => {
  const root=document.querySelector('[data-digital-process][data-external="1"]');if(!root)return;
  const storageKey='digitalisation-process-language';let language='en';
  try{if(localStorage.getItem(storageKey)==='es')language='es';}catch(_){}
  const spanish={
    'Pending actions':'Acciones pendientes',
    'Download all':'Descargar todos','Preparing ZIP…':'Preparando ZIP…','ZIP downloaded.':'ZIP descargado.',
    'Download all Marking records for this row (Extra help excluded).':'Descargar los registros de corrección de esta fila (sin Extra help).',
    'Your session has expired. Sign in again.':'Tu sesión venció. Volvé a iniciar sesión.',
    'There are no Marking records to download for this row.':'Esta fila no tiene registros de corrección para descargar.',
    'The Marking records ZIP could not be prepared. No ZIP was downloaded. Please retry.':'No se pudo preparar el ZIP de registros de corrección. No se descargó ningún ZIP. Volvé a intentarlo.',
    'Tasks for the digitalisation company · All sessions in this bundle':'Tareas de la empresa de digitalización · Todas las sesiones de este bundle',
    'Digitisation & closed-ended marking':'Digitalización y corrección de tareas cerradas',
    'Results file preparation':'Preparación del archivo de resultados',
    'Sinapsis upload':'Carga en Sinapsis',
    'Next action':'Próxima acción',
    'No pending actions for the digitalisation company in this bundle.':'No hay acciones pendientes para la empresa de digitalización en este bundle.',
    'The digitalisation company must begin digitising the exam papers and marking the closed-ended tasks.':'La empresa de digitalización debe comenzar a digitalizar los exámenes y corregir las tareas cerradas.',
    'The digitalisation company is currently digitising the exam papers and marking the closed-ended tasks.':'La empresa de digitalización está digitalizando los exámenes y corrigiendo las tareas cerradas.',
    'The digitalisation company must now transfer the final results to the Import results file for Sinapsis.':'La empresa de digitalización debe transferir los resultados finales al archivo de importación de resultados para Sinapsis.',
    'The digitalisation company must now upload the Results import file to Sinapsis.':'La empresa de digitalización debe cargar el archivo de importación de resultados en Sinapsis.',
    'Completed in Sinapsis':'Completado en Sinapsis','This row is Completed in Sinapsis and is locked.':'Esta fila está completada en Sinapsis y no se puede editar.',

    'Provisional totals':'Totales provisionales','Confirmed figures':'Cifras confirmadas','Estimated figures':'Cifras estimadas',
    'Confirmed sessions use Submitted exam totals. Pending sessions use estimated registrations; final quantities depend on attendance.':'Las sesiones confirmadas muestran los totales de exámenes entregados. Las pendientes muestran inscripciones estimadas; las cantidades finales dependen de la asistencia.',

    'Submitted exams':'Exámenes entregados','Submitted totals by module':'Totales entregados por módulo','Submitted exam totals':'Totales de exámenes entregados','Exact totals from Submitted exam records in Sinapsis for each session.':'Cantidades exactas de Submitted exam records in Sinapsis de cada sesión.','— Module not included.':'— Módulo no incluido.',

    'BUNDLES TO BE SHIPPED':'BUNDLES POR ENVIAR','Bundle shipment overview':'Resumen del envío del bundle','BUNDLE SHIPMENT OVERVIEW':'RESUMEN DEL ENVÍO DEL BUNDLE',
    'Shipped':'Enviado','To be shipped':'Por enviar','Shipment date':'Fecha de envío','View sessions and approximate candidates':'Ver sesiones y cantidades aproximadas de candidatos',
    'Approximate totals by module':'Totales aproximados por módulo','Approximate candidates':'Candidatos aproximados','Sessions in this bundle':'Sesiones de este bundle','sessions':'sesiones',
    'No sessions added yet.':'Todavía no se agregaron sesiones.','Approximate figures':'Cantidades aproximadas',
    'Figures are based on the latest registrations. Final quantities depend on the candidates present and absent at each exam session.':'Las cantidades se basan en las últimas inscripciones. Las cantidades finales dependen de los candidatos presentes y ausentes en cada sesión de examen.',
    '— Module not included or registration figures not yet available.':'— Módulo no incluido o cantidades de inscripciones todavía no disponibles.',

    '+ Add Extra help':'+ Agregar ayuda adicional','Candidate who received extra help':'Candidato que recibió ayuda adicional','Candidate number:':'Número de candidato:',
    'Link to the RW exam:':'Enlace al examen RW:','Link to the LS exam:':'Enlace al examen LS:','Link to the S exam:':'Enlace al examen S:',
    'Confirm':'Confirmar','Cancel':'Cancelar','Reviewed':'Revisado','Pending review':'Pendiente de revisión','Mark as reviewed':'Marcar como revisado','Return to pending review':'Volver a pendiente de revisión',
    'Delete this Extra help record?':'¿Eliminar este registro de ayuda adicional?',
    'Return this Extra help record to pending review? Marking status will return to In progress if completed, and Results status will return to Pending.':'¿Volver a dejar este registro de ayuda adicional pendiente de revisión? Si la corrección está completada, volverá a En curso y los resultados volverán a Pendiente.',
    'Review all Extra help records before completing Marking status.':'Revisá todos los registros de ayuda adicional antes de completar la corrección.',
    'Enter a candidate number (up to 80 characters).':'Ingresá un número de candidato (hasta 80 caracteres).','Enter a valid http or https exam link.':'Ingresá un enlace al examen válido (http o https).',
    'This Extra help record does not belong to this row.':'Este registro de ayuda adicional no corresponde a esta fila.',
    'Reconfirm Extra help deletion.':'Confirmá la eliminación del registro de ayuda adicional.','Reconfirm returning Extra help to pending review.':'Confirmá que el registro de ayuda adicional vuelva a pendiente de revisión.',
    'Select a valid Extra help review status.':'Seleccioná un estado de revisión válido para la ayuda adicional.',

    'Mark as verified':'Marcar como verificado','Mark as unverified':'Marcar como no verificado','Verified':'Verificado','Not verified':'Sin verificar',
    'This Marking record does not belong to this row.':'Este registro de corrección no pertenece a esta fila.','Select a valid verification status.':'Seleccioná un estado de verificación válido.',
    'Marking status':'Estado de corrección','Results status':'Estado de resultados','In progress':'En curso','Partially completed':'Parcialmente completado',
    'marking criteria set':'criterios de corrección','Sinapsis access details':'Datos de acceso a Sinapsis','Sinapsis access details for markers':'Datos de acceso a Sinapsis para correctores',
    'Use the following credentials to ':'Utilizá las siguientes credenciales para ','access Sinapsis':'acceder a Sinapsis',' and upload marks for the different modules of an exam session:':' y cargar las notas de los distintos módulos de una sesión de examen:',
    'Username':'Usuario','Password':'Contraseña','Copy':'Copiar','Close':'Cerrar','Select and copy':'Seleccioná y copiá',
    'Select a valid Marking status.':'Seleccioná un estado de corrección válido.','Upload at least one Marking record first.':'Primero cargá al menos un registro de corrección.',
    'Complete Marking status and upload at least one Results record before completing this row.':'Completá la corrección y cargá al menos un registro de resultados antes de completar esta fila.',

    'Digitalisation process':'Proceso de digitalización',
    'Examination records and results · Changes save automatically':'Registros de exámenes y resultados · Los cambios se guardan automáticamente',
    'SHIPPED BUNDLES':'BUNDLES ENVIADOS','Shipped bundle filter':'Filtro de bundles enviados','Digitalisation bundles':'Bundles de digitalización',
    'Exam session':'Sesión de examen','Module':'Módulo','Shipped packaged':'Paquetes enviados','Submitted exams record':'Listado de exámenes entregados',
    'Digitalised exams folder':'Carpeta de exámenes digitalizados','Marking record':'Registro de corrección','Results record':'Registro de resultados','Sinapsis results':'Resultados en Sinapsis',
    'Reading and writing':'Lectura y escritura','Listening and speaking':'Comprensión auditiva y expresión oral','Speaking':'Expresión oral',
    'Pending':'Pendiente','Completed':'Completado','Shipment':'Envío','rows completed · Shipment':'filas completadas · Envío',
    'No shipped bundles yet':'Todavía no hay bundles enviados','Bundles appear here after the internal team confirms Shipped.':'Los bundles aparecerán aquí cuando el equipo interno confirme su envío.',
    'Access folder ↗':'Abrir carpeta ↗','Not configured':'Sin configurar','+ Upload Excel':'+ Cargar Excel','Drop files or click to browse':'Arrastrá archivos o hacé clic para seleccionarlos',
    'Replace':'Reemplazar','Delete':'Eliminar','? The previous file will be moved to the Drive trash.':'? El archivo anterior se enviará a la papelera de Drive.',
    '? It will be moved to the Drive trash.':'? El archivo se enviará a la papelera de Drive.',
    'Saving…':'Guardando…','Saved':'Guardado','Retry':'Reintentar','Loading shipped bundles…':'Cargando bundles enviados…',
    'Close file preview':'Cerrar vista previa','Open in Drive / download ↗':'Abrir en Drive / descargar ↗',
    'Select Excel files (.xlsx or .xls); replacement requires one file.':'Seleccioná archivos Excel (.xlsx o .xls). Para reemplazar un archivo, seleccioná uno solo.',
    'This portal link is no longer available. Please contact Path Examinations.':'Este enlace ya no está disponible. Contactá a Path Examinations.',
    'The record could not be loaded. Please retry.':'No se pudo cargar el registro. Volvé a intentarlo.',
    'The record could not be saved.':'No se pudo guardar el registro.',
    'Failed to fetch':'No se pudo conectar con el servidor. Volvé a intentarlo.',
    'Load failed':'No se pudo conectar con el servidor. Volvé a intentarlo.',
    'NetworkError when attempting to fetch resource.':'No se pudo conectar con el servidor. Volvé a intentarlo.',
    'The record could not be saved. Your files have been kept; please retry.':'No se pudo guardar el registro. Se conservaron los archivos seleccionados; volvé a intentarlo.',
    'Security token expired. Open your portal link again and retry.':'La sesión de seguridad venció. Abrí nuevamente el enlace del portal y volvé a intentarlo.',
    'Only the internal team can reopen completed records.':'Solo el equipo interno puede reabrir los registros completados.',
    'This row is Completed and is locked.':'Esta fila está completada y no se puede editar.',
    'This row changed. Review the latest files before retrying.':'Esta fila cambió. Revisá los archivos actualizados antes de volver a intentarlo.',
    'Upload at least one Marking record and one Results record before completing this row.':'Cargá al menos un registro de corrección y uno de resultados antes de completar esta fila.',
    'Select Marking record or Results record.':'Seleccioná Registro de corrección o Registro de resultados.',
    'This file does not belong to this row.':'Este archivo no pertenece a esta fila.',
    'Reconfirm file deletion or replacement.':'Confirmá la eliminación o el reemplazo del archivo.',
    'Select one or more Excel files, or one file to replace an existing record.':'Seleccioná uno o más archivos Excel, o un solo archivo para reemplazar uno existente.',
    'Select a valid process action.':'Seleccioná una acción válida.',
    'Invalid request identifier.':'El identificador de la solicitud no es válido.',
    'Upload a single Excel file (.xlsx or .xls).':'Cargá un archivo Excel (.xlsx o .xls).',
    'The selected file is not a valid Excel workbook.':'El archivo seleccionado no es un libro de Excel válido.',
    'The selected document is empty.':'El documento seleccionado está vacío.',
    'The document could not be saved in Google Drive. Please retry or ask an administrator to check the destination folder.':'No se pudo guardar el documento en Google Drive. Volvé a intentarlo o pedile al administrador que revise la carpeta de destino.',
    'Reopen results record':'Reabrir registro de resultados','Close reopening':'Cerrar reapertura','Also enable editing in the external portal':'Habilitar también la edición en el portal externo',
    'If left unchecked, the row remains locked in the external portal.':'Si no se marca, la fila seguirá bloqueada en el portal externo.','Cancel':'Cancelar','Reopen':'Reabrir'
  };
  const t=text=>language==='es'?(spanish[text]??text):text;
  const apply=()=>{
    document.documentElement.lang=language;document.title=t('Digitalisation process')+' · Path International Examinations';
    root.querySelectorAll('[data-dpp-i18n]').forEach(node=>node.textContent=t(node.dataset.dppI18n));
    root.querySelectorAll('[data-dpp-i18n-aria]').forEach(node=>node.setAttribute('aria-label',t(node.dataset.dppI18nAria)));
    const select=root.querySelector('[data-dpp-language]');if(select)select.value=language;
  };
  window.DigitalisationLanguage={t,apply,get:()=>language,set(value){language=value==='es'?'es':'en';try{localStorage.setItem(storageKey,language);}catch(_){}apply();}};
  apply();
})();
