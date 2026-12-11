import {
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";

import logo from "./assets/sidebar-logo.png";
import "./App.css";


// Same origin by default: in production FastAPI serves this site,
// in development Vite proxies /citizen to the backend.
const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? "";


function App() {
  const [
    validation,
    setValidation,
  ] = useState(null);

  const [
    validating,
    setValidating,
  ] = useState(false);

  const [
    processing,
    setProcessing,
  ] = useState(false);

  const [
    completed,
    setCompleted,
  ] = useState(false);

  const [
    jobId,
    setJobId,
  ] = useState(null);

  const [
    progress,
    setProgress,
  ] = useState(null);

  const [
    openGroup,
    setOpenGroup,
  ] = useState(null);

  const [
    error,
    setError,
  ] = useState("");

  const [
    source,
    setSource,
  ] = useState(null);

  const [
    connection,
    setConnection,
  ] = useState(null);

  const [
    checking,
    setChecking,
  ] = useState(false);

  const [
    logs,
    setLogs,
  ] = useState([]);

  const lastBatchRef =
    useRef(0);


  // -----------------------------------------------------------------------
  // Activity Log
  // -----------------------------------------------------------------------

  const addLog = useCallback(
    (
      level,
      message,
    ) => {
      setLogs(
        (previous) => [
          {
            id:
              Date.now()
              + Math.random(),
            time:
              new Date()
                .toLocaleTimeString(
                  "az-AZ",
                  { hour12: false },
                ),
            level,
            message,
          },
          ...previous,
        ].slice(0, 200)
      );
    },
    []
  );


  // -----------------------------------------------------------------------
  // Helpers
  // -----------------------------------------------------------------------

  const getErrorMessage =
    async (
      response,
      fallback,
    ) => {
      const contentType =
        response.headers.get(
          "content-type"
        );

      if (
        contentType?.includes(
          "application/json"
        )
      ) {
        const data =
          await response.json();

        return (
          data.detail
          || fallback
        );
      }

      const text =
        await response.text();

      return (
        text
        || fallback
      );
    };


  const getInvalidGroup = (
    field
  ) => {
    if (!validation) {
      return [];
    }

    return (
      validation
        .invalid_records
        .filter(
          (item) =>
            item.field
            === field
        )
    );
  };


  // -----------------------------------------------------------------------
  // Initial Load: Backend + Data Source
  // -----------------------------------------------------------------------

  useEffect(
    () => {
      const loadSource =
        async () => {
          try {
            const response =
              await fetch(
                `${API_BASE_URL}/citizen/source`
              );

            if (!response.ok) {
              throw new Error(
                `HTTP ${response.status}`
              );
            }

            const data =
              await response.json();

            setSource(data);

            addLog(
              "success",
              "Backend-ə qoşuldu.",
            );

            addLog(
              "info",
              (
                "Mənbə: "
                + (
                  data.database.table
                  || "custom query"
                )
                + " @ "
                + data.database.host
              ),
            );

          } catch (err) {
            addLog(
              "error",
              (
                "Backend-ə qoşulmaq "
                + "alınmadı: "
                + err.message
              ),
            );
          }
        };

      loadSource();
    },
    [addLog]
  );


  // -----------------------------------------------------------------------
  // Test DB Connection
  // -----------------------------------------------------------------------

  const handleCheckConnection =
    async () => {
      setChecking(true);
      setConnection(null);

      addLog(
        "info",
        "Oracle bağlantısı yoxlanılır...",
      );

      const started =
        performance.now();

      try {
        const response =
          await fetch(
            `${API_BASE_URL}/citizen/db-check`
          );

        const seconds = (
          (
            performance.now()
            - started
          ) / 1000
        ).toFixed(1);

        if (!response.ok) {
          const message =
            await getErrorMessage(
              response,
              "Bağlantı uğursuz oldu.",
            );

          setConnection({
            ok: false,
            message,
          });

          addLog(
            "error",
            `${message} (${seconds}s)`,
          );

          return;
        }

        const data =
          await response.json();

        setConnection({
          ok: true,
          message: (
            `Bağlantı uğurludur · `
            + `${data.row_count} qeyd`
          ),
        });

        addLog(
          "success",
          (
            "Oracle bağlantısı uğurludur "
            + `(v${data.server_version}, `
            + `${data.row_count} qeyd, `
            + `${seconds}s).`
          ),
        );

      } catch (err) {
        setConnection({
          ok: false,
          message: err.message,
        });

        addLog(
          "error",
          err.message,
        );

      } finally {
        setChecking(false);
      }
    };


  // -----------------------------------------------------------------------
  // Load From Database
  // -----------------------------------------------------------------------

  const handleLoadFromDb =
    async () => {
      setError("");
      setValidation(null);
      setJobId(null);
      setProgress(null);
      setCompleted(false);
      setProcessing(false);
      setOpenGroup(null);

      addLog(
        "info",
        "Qeydlər bazadan oxunur...",
      );

      try {
        setValidating(true);

        const response =
          await fetch(
            (
              `${API_BASE_URL}`
              + "/citizen/validate"
            ),
            {
              method: "POST",
            }
          );

        if (!response.ok) {
          throw new Error(
            await getErrorMessage(
              response,
              (
                "Bazadan oxuma "
                + "uğursuz oldu."
              ),
            )
          );
        }

        const data =
          await response.json();

        setValidation(data);

        addLog(
          "success",
          (
            `${data.total} qeyd oxundu: `
            + `${data.valid} etibarlı, `
            + `${data.invalid} etibarsız.`
          ),
        );

      } catch (err) {
        addLog(
          "error",
          err.message,
        );

        setError(
          err.message
          || (
            "Validation zamanı "
            + "xəta baş verdi."
          )
        );

      } finally {
        setValidating(false);
      }
    };


  // -----------------------------------------------------------------------
  // Start Processing
  // -----------------------------------------------------------------------

  const handleProcess =
    async () => {
      if (
        !validation
        ||
        validation.valid === 0
      ) {
        return;
      }

      try {
        setError("");
        setCompleted(false);
        setProcessing(true);
        setProgress(null);

        const response =
          await fetch(
            (
              `${API_BASE_URL}`
              + "/citizen/process"
            ),
            {
              method: "POST",
            }
          );

        if (!response.ok) {
          throw new Error(
            await getErrorMessage(
              response,
              (
                "Citizen-MS "
                + "processing "
                + "could not start."
              ),
            )
          );
        }

        const data =
          await response.json();

        lastBatchRef.current = 0;

        addLog(
          "info",
          (
            `Processing başladı: `
            + `${data.total} qeyd, `
            + `${data.total_batches} batch `
            + `(job ${data.job_id.slice(0, 8)}).`
          ),
        );

        setJobId(
          data.job_id
        );

        setProgress(
          {
            status:
              data.status,

            total:
              data.total,

            processed:
              0,

            remaining:
              data.total,

            current_batch:
              0,

            total_batches:
              data.total_batches,

            batch_start:
              0,

            batch_end:
              0,

            progress_percent:
              0,

            message:
              "Starting processing...",
          }
        );

      } catch (err) {
        addLog(
          "error",
          err.message,
        );

        setProcessing(
          false
        );

        setError(
          err.message
          || (
            "Citizen-MS processing "
            + "zamanı xəta baş verdi."
          )
        );
      }
    };


  // -----------------------------------------------------------------------
  // Poll Processing Status
  // -----------------------------------------------------------------------

  useEffect(
    () => {
      if (!jobId) {
        return undefined;
      }

      const interval =
        setInterval(
          async () => {
            try {
              const response =
                await fetch(
                  (
                    `${API_BASE_URL}`
                    + `/citizen/status/${jobId}`
                  )
                );

              if (!response.ok) {
                return;
              }

              const data =
                await response.json();

              setProgress(
                data
              );

              if (
                data.current_batch
                > lastBatchRef.current
              ) {
                lastBatchRef.current =
                  data.current_batch;

                addLog(
                  "info",
                  (
                    `Batch ${data.current_batch}`
                    + `/${data.total_batches} bitdi `
                    + `(${data.batch_start}–`
                    + `${data.batch_end}, `
                    + `${data.progress_percent}%).`
                  ),
                );
              }

              if (
                data.status
                === "COMPLETED"
              ) {
                setProcessing(
                  false
                );

                setCompleted(
                  true
                );

                addLog(
                  "success",
                  (
                    `Processing tamamlandı: `
                    + `${data.total} qeyd.`
                  ),
                );

                clearInterval(
                  interval
                );
              }

              if (
                data.status
                === "FAILED"
              ) {
                setProcessing(
                  false
                );

                setError(
                  (
                    data.message
                    || "Processing failed."
                  )
                );

                addLog(
                  "error",
                  (
                    data.message
                    || "Processing failed."
                  ),
                );

                clearInterval(
                  interval
                );
              }

            } catch {
              // Next polling cycle can retry.
            }
          },
          700
        );

      return () => {
        clearInterval(
          interval
        );
      };
    },
    [jobId, addLog]
  );


  // -----------------------------------------------------------------------
  // Invalid Group
  // -----------------------------------------------------------------------

  const renderInvalidGroup = (
    field,
    title,
    count
  ) => {
    if (
      count === 0
    ) {
      return null;
    }

    const records =
      getInvalidGroup(
        field
      );

    const isOpen =
      openGroup === field;

    return (
      <div className="invalid-group">

        <button
          className="invalid-group-header"
          type="button"
          onClick={() =>
            setOpenGroup(
              isOpen
                ? null
                : field
            )
          }
        >

          <div className="invalid-group-name">

            <span className="invalid-group-label">
              {title}
            </span>

            <span className="invalid-group-description">

              {field === "FIN"
                && "FIN format or duplicate issue"}

              {field === "DOB"
                && "Missing or invalid birth date"}

              {field === "FIN_DOB"
                && "Both FIN and DOB contain errors"}

            </span>

          </div>

          <div className="invalid-group-right">

            <span className="invalid-group-count">
              {count}
            </span>

            <span className="invalid-group-toggle">
              {isOpen ? "−" : "+"}
            </span>

          </div>

        </button>


        {isOpen && (

          <div className="invalid-group-content">

            {records.map(
              (item) => (

                <div
                  className="invalid-row-item"
                  key={item.id}
                >

                  <span className="invalid-id">
                    {item.id}
                  </span>

                  <span>
                    Row {item.row}
                  </span>

                  <span>
                    FIN:
                    {" "}
                    <strong>
                      {item.fin || "-"}
                    </strong>
                  </span>

                  <span>
                    DOB:
                    {" "}
                    <strong>
                      {item.dob || "-"}
                    </strong>
                  </span>

                  <span className="invalid-reason">
                    {item.reason}
                  </span>

                </div>

              )
            )}

          </div>

        )}

      </div>
    );
  };


  // -----------------------------------------------------------------------
  // UI
  // -----------------------------------------------------------------------

  return (
    <div className="page">

      <div className="container">

        <div className="top-header">

          <img
            src={logo}
            alt="ABB"
            className="logo"
          />

        </div>


        <div className="header">

          <p>
            FIN və doğum tarixi
            bazadan oxunacaq və
            əvvəlcə yoxlanılacaq.
          </p>

        </div>


        {/* Data Source */}

        <div className="source-card">

          <div className="source-card-header">

            <span className="source-label">
              MƏLUMAT MƏNBƏYİ
            </span>

            {connection && (
              <span
                className={
                  "connection-badge "
                  + (
                    connection.ok
                      ? "connection-ok"
                      : "connection-fail"
                  )
                }
              >
                {connection.ok
                  ? "● Qoşuldu"
                  : "● Qoşulmadı"}
              </span>
            )}

          </div>

          <div className="source-grid">

            <div>
              <span>Oracle server</span>
              <strong>
                {source
                  ? (
                    `${source.database.host}`
                    + `:${source.database.port}`
                  )
                  : "—"}
              </strong>
            </div>

            <div>
              <span>Service</span>
              <strong>
                {source?.database
                  .service_name
                  || "—"}
              </strong>
            </div>

            <div>
              <span>Cədvəl</span>
              <strong>
                {source
                  ? (
                    source.database.table
                    || "custom query"
                  )
                  : "—"}
              </strong>
            </div>

            <div>
              <span>Citizen-MS</span>
              <strong>
                {source?.citizen_ms_host
                  || "—"}
              </strong>
            </div>

            <div>
              <span>Batch</span>
              <strong>
                {source
                  ? (
                    `${source.batch_size} qeyd · `
                    + `${source.parallel_requests} paralel`
                  )
                  : "—"}
              </strong>
            </div>

            <div>
              <span>Limit</span>
              <strong>
                {source
                  ? `${source.max_records} qeyd`
                  : "—"}
              </strong>
            </div>

          </div>

          {connection && (
            <p
              className={
                "connection-message "
                + (
                  connection.ok
                    ? "connection-ok"
                    : "connection-fail"
                )
              }
            >
              {connection.message}
            </p>
          )}

          <div className="action-row">

            <button
              className="secondary-button"
              type="button"
              onClick={
                handleCheckConnection
              }
              disabled={
                checking
                || validating
                || processing
              }
            >
              {checking
                ? "Yoxlanılır..."
                : "Bağlantını yoxla"}
            </button>

            <button
              className="process-button"
              type="button"
              onClick={
                handleLoadFromDb
              }
              disabled={
                validating
                || processing
              }
            >
              {validating
                ? "Bazadan oxunur..."
                : validation
                ? "Bazadan yenidən yüklə"
                : "Bazadan yüklə"}
            </button>

          </div>

        </div>


        {error && (

          <div className="error-message">
            {error}
          </div>

        )}


        {/* Validation */}

        {validation && (

          <>

            <div className="summary-grid">

              <div className="summary-card">

                <strong>
                  {validation.total}
                </strong>

                <span>
                  RECORDS
                </span>

              </div>


              <div className="summary-card">

                <strong>
                  {validation.valid}
                </strong>

                <span>
                  VALID
                </span>

              </div>


              <div className="summary-card">

                <strong>
                  {validation.invalid}
                </strong>

                <span>
                  INVALID
                </span>

              </div>

            </div>


            {validation.invalid > 0 && (

              <div className="invalid-panel">

                <div className="invalid-panel-title">

                  <strong>
                    {validation.invalid}
                  </strong>

                  <span>
                    record processing-ə
                    göndərilməyəcək
                  </span>

                </div>


                <div className="invalid-groups">

                  {renderInvalidGroup(
                    "FIN",
                    "FIN errors",
                    validation.fin_errors
                  )}

                  {renderInvalidGroup(
                    "DOB",
                    "DOB errors",
                    validation.dob_errors
                  )}

                  {renderInvalidGroup(
                    "FIN_DOB",
                    "FIN + DOB errors",
                    validation.fin_dob_errors
                  )}

                </div>

              </div>

            )}


            {validation.valid > 0 && (

              <button
                className="process-button"
                type="button"
                onClick={
                  handleProcess
                }
                disabled={
                  processing
                  || completed
                }
              >

                {processing
                  ? "Processing..."
                  : completed
                  ? "Processing completed"
                  : (
                    `Process ${
                      validation.valid
                    } Valid Records`
                  )}

              </button>

            )}

          </>

        )}


        {/* Batch Progress */}

        {processing && progress && (

          <div className="progress-card">

            <div className="progress-header">

              <div>

                <span className="progress-label">
                  CITIZEN-MS PROCESSING
                </span>

                <h2>
                  Batch
                  {" "}
                  {progress.current_batch || 1}
                  {" "}
                  of
                  {" "}
                  {progress.total_batches}
                </h2>

              </div>


              <strong className="progress-percent">
                {progress.progress_percent}
                %
              </strong>

            </div>


            <div className="progress-track">

              <div
                className="progress-fill"
                style={{
                  width:
                    `${progress.progress_percent}%`,
                }}
              />

            </div>


            <div className="progress-meta">

              <div>
                <span>
                  Current range
                </span>

                <strong>
                  {progress.batch_start || 1}
                  {" – "}
                  {progress.batch_end || 100}
                </strong>
              </div>


              <div>
                <span>
                  Processed
                </span>

                <strong>
                  {progress.processed}
                  {" / "}
                  {progress.total}
                </strong>
              </div>


              <div>
                <span>
                  Remaining
                </span>

                <strong>
                  {progress.remaining}
                </strong>
              </div>

            </div>


            <p className="progress-message">
              {progress.message}
            </p>

          </div>

        )}


        {/* Completed */}

        {completed && progress && (

          <div className="completion-card">

            <div className="completion-icon">
              ✓
            </div>

            <div>

              <h2>
                Processing completed
              </h2>

              <p>
                {progress.total}
                {" "}
                valid records were processed.
              </p>

            </div>

          </div>

        )}

        {/* Activity Log */}

        <div className="log-card">

          <div className="log-header">

            <span className="source-label">
              FƏALİYYƏT JURNALI
            </span>

            {logs.length > 0 && (
              <button
                className="log-clear"
                type="button"
                onClick={() =>
                  setLogs([])
                }
              >
                Təmizlə
              </button>
            )}

          </div>

          {logs.length === 0 ? (

            <p className="log-empty">
              Hələ fəaliyyət yoxdur.
            </p>

          ) : (

            <ul className="log-list">

              {logs.map(
                (entry) => (

                  <li
                    key={entry.id}
                    className={
                      `log-item log-${entry.level}`
                    }
                  >

                    <span className="log-time">
                      {entry.time}
                    </span>

                    <span className="log-dot" />

                    <span className="log-message">
                      {entry.message}
                    </span>

                  </li>

                )
              )}

            </ul>

          )}

        </div>

      </div>

    </div>
  );
}


export default App;