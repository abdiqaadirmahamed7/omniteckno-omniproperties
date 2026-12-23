function ModulePage({ title }) {
  return (
    <>
      <div className="page-heading">
        <h1>{title}</h1>
        <p>Manage your {title.toLowerCase()}.</p>
      </div>

      <div className="content-card">
        <h2>{title} Management</h2>
        <p>This module is under development.</p>
      </div>
    </>
  );
}

export default ModulePage;