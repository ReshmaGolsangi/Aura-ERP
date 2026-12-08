// Field/column definitions for the generic CRUD screens (see pages/CrudPage.jsx).
// cfg.editRoles = roles allowed to add/edit/delete (Admin is always allowed). Others see the list read-only.
export const STATES = ['Maharashtra', 'Gujarat', 'Karnataka', 'Delhi', 'Tamil Nadu', 'Telangana', 'West Bengal', 'Rajasthan', 'Uttar Pradesh', 'Madhya Pradesh', 'Kerala', 'Punjab', 'Haryana', 'Goa', 'Other'];
const TITLES = [{ value: '', label: 'Mr./Ms. (generic)' }, 'Mr.', 'Ms.', 'Mrs.', 'Dr.'];
const today = () => new Date().toISOString().slice(0, 10);

export const customerCfg = {
  title: 'Customers', endpoint: 'customers', editRoles: ['SALES', 'SALES_MANAGER'],
  columns: ['name', 'contact_person', 'phone', 'email', 'city', 'state'],
  fields: [
    { name: 'name', label: 'Company Name', required: true }, { name: 'title', label: 'Salutation (Kind attention: …)', options: TITLES },
    { name: 'contact_person', label: 'Contact Person' }, { name: 'phone', label: 'Phone' },
    { name: 'email', label: 'Email', type: 'email' }, { name: 'gstin', label: 'GSTIN' }, { name: 'city', label: 'City' },
    { name: 'state', label: 'State', options: STATES }, { name: 'address', label: 'Address', type: 'textarea' }],
};
export const productCfg = {
  title: 'Products', endpoint: 'products', editRoles: [],
  columns: ['code', 'name', 'hsn_sac', 'unit_price', 'gst_percent', 'is_active'],
  fields: [
    { name: 'code', label: 'Product Code', required: true }, { name: 'name', label: 'Name', required: true },
    { name: 'hsn_sac', label: 'HSN/SAC' }, { name: 'unit_price', label: 'Unit Price (ex-GST)', type: 'number' },
    { name: 'gst_percent', label: 'GST %', type: 'number', default: 18 },
    { name: 'is_active', label: 'Active', type: 'checkbox', default: true },
    { name: 'description', label: 'Description', type: 'textarea' }],
};
const ROLE_OPTIONS = [
  { value: 'SALES', label: 'Sales Executive' }, { value: 'SALES_MANAGER', label: 'Sales Manager' },
  { value: 'PURCHASE_MANAGER', label: 'Purchase Manager' }, { value: 'ACCOUNTS', label: 'Accounts' },
  { value: 'HR', label: 'HR' }, { value: 'ADMIN', label: 'Admin (Super Admin)' }];
export const staffCfg = {
  title: 'Staff Logins & Sales Hierarchy', endpoint: 'users', editRoles: [],
  columns: ['username', 'first_name', 'last_name', 'email', 'role_label', 'manager_name', 'is_active'],
  fields: [
    { name: 'username', label: 'Username', required: true }, { name: 'first_name', label: 'First Name' },
    { name: 'last_name', label: 'Last Name' }, { name: 'email', label: 'Email (used for approval notifications)', type: 'email' },
    { name: 'role', label: 'Role', options: ROLE_OPTIONS, default: 'SALES' },
    { name: 'sales_manager', label: 'Reporting Sales Manager', lookup: 'users', lookupLabel: 'username', lookupRole: 'SALES_MANAGER' },
    { name: 'password', label: 'Password (leave blank to keep)', type: 'password' },
    { name: 'is_active', label: 'Active', type: 'checkbox', default: true }],
};
export const targetCfg = {
  title: 'Targets (ex-GST, per FY)', endpoint: 'targets', editRoles: [],
  columns: ['staff_name', 'fy', 'amount'],
  fields: [
    { name: 'staff', label: 'Staff', lookup: 'users', lookupLabel: 'username', required: true },
    { name: 'fy', label: 'Financial Year (e.g. 2026-27)', required: true },
    { name: 'amount', label: 'Target Amount', type: 'number', required: true }],
};
export const distributorCfg = {
  title: 'Distributors', endpoint: 'distributors', editRoles: ['PURCHASE_MANAGER'],
  columns: ['name', 'contact_person', 'phone', 'email', 'state'],
  fields: [
    { name: 'name', label: 'Distributor Name', required: true }, { name: 'title', label: 'Salutation (Kind attention: …)', options: TITLES },
    { name: 'contact_person', label: 'Contact Person' }, { name: 'phone', label: 'Phone' },
    { name: 'email', label: 'Email', type: 'email' }, { name: 'gstin', label: 'GSTIN' },
    { name: 'state', label: 'State', options: STATES }, { name: 'address', label: 'Address', type: 'textarea' }],
};
export const distProductCfg = {
  title: 'Distributor Products (what each distributor supplies + our cost)', endpoint: 'distributor-products', editRoles: ['PURCHASE_MANAGER'],
  columns: ['distributor_name', 'product_code', 'product_name', 'cost_price'],
  fields: [
    { name: 'distributor', label: 'Distributor', lookup: 'distributors', lookupLabel: 'name', required: true },
    { name: 'product', label: 'Product', lookup: 'products', lookupLabel: 'code', required: true },
    { name: 'cost_price', label: 'Cost Price (ex-GST)', type: 'number' }],
};

// ORC master: everyone who may receive an ORC (commission). PAN is compulsory and unique.
export const orcRecipientCfg = {
  title: 'ORC Master (recipients with PAN)', endpoint: 'orc-recipients', editRoles: ['ACCOUNTS'],
  columns: ['name', 'pan', 'phone', 'email', 'bank_name', 'is_active'],
  fields: [
    { name: 'name', label: 'Recipient Name', required: true },
    { name: 'pan', label: 'PAN (e.g. ABCDE1234F)', required: true },
    { name: 'phone', label: 'Phone' }, { name: 'email', label: 'Email', type: 'email' },
    { name: 'bank_name', label: 'Bank' }, { name: 'bank_account', label: 'Bank Account No.' }, { name: 'bank_ifsc', label: 'IFSC' },
    { name: 'address', label: 'Address', type: 'textarea' },
    { name: 'is_active', label: 'Active', type: 'checkbox', default: true }],
};

// ------------------------------ HR ------------------------------
const EMP = { name: 'employee', label: 'Employee', lookup: 'employees', lookupLabel: 'display_name', required: true };
export const hrEmployeeCfg = {
  title: 'HR — Employee Master', endpoint: 'employees', editRoles: ['HR'],
  columns: ['staff_id', 'first_name', 'last_name', 'branch', 'department', 'designation', 'joining_date', 'status', 'reporting_manager_name'],
  fields: [
    { name: 'first_name', label: 'First Name', required: true }, { name: 'last_name', label: 'Last Name' },
    { name: 'email', label: 'Work Email', type: 'email' }, { name: 'phone', label: 'Phone' },
    { name: 'branch', label: 'Branch' }, { name: 'department', label: 'Department' }, { name: 'designation', label: 'Designation' },
    { name: 'user', label: 'Login Account (optional)', lookup: 'users', lookupLabel: 'username' },
    { name: 'reporting_manager', label: 'Reporting Manager', lookup: 'employees', lookupLabel: 'display_name' },
    { name: 'joining_date', label: 'Joining Date', type: 'date' }, { name: 'salary', label: 'Monthly Salary', type: 'number' },
    { name: 'target_amount', label: 'Target Amount', type: 'number' },
    { name: 'status', label: 'Employment Status', options: [{ value: 'ACTIVE', label: 'Active' }, { value: 'NOTICE', label: 'Notice Period' }, { value: 'RELIEVED', label: 'Relieved' }, { value: 'INACTIVE', label: 'Inactive' }], default: 'ACTIVE' },
    { name: 'resignation_date', label: 'Resignation Date', type: 'date' }, { name: 'notice_period_days', label: 'Notice Period (Days)', type: 'number' },
    { name: 'relieving_date', label: 'Relieving Date', type: 'date' }, { name: 'notes', label: 'Notes', type: 'textarea' }],
};
export const branchCfg = {
  title: 'Branches', endpoint: 'branches', editRoles: ['HR'], columns: ['name', 'city', 'is_active'],
  fields: [{ name: 'name', label: 'Branch Name', required: true }, { name: 'city', label: 'City' },
    { name: 'address', label: 'Address', type: 'textarea' }, { name: 'is_active', label: 'Active', type: 'checkbox', default: true }],
};
export const departmentCfg = {
  title: 'Departments', endpoint: 'departments', editRoles: ['HR'], columns: ['name', 'branch_name', 'is_active'],
  fields: [{ name: 'name', label: 'Department Name', required: true }, { name: 'branch', label: 'Branch', lookup: 'branches', lookupLabel: 'name' },
    { name: 'is_active', label: 'Active', type: 'checkbox', default: true }],
};
export const leaveTypeCfg = {
  title: 'Leave Types', endpoint: 'leave-types', editRoles: ['HR'], columns: ['name', 'days_per_year', 'is_paid'],
  fields: [{ name: 'name', label: 'Leave Type', required: true }, { name: 'days_per_year', label: 'Days per year', type: 'number', default: 12 },
    { name: 'is_paid', label: 'Paid leave', type: 'checkbox', default: true }],
};
export const attendanceCfg = {
  title: 'Attendance Register', endpoint: 'attendance', editRoles: ['HR'],
  columns: ['date', 'employee_name', 'status', 'check_in', 'check_out', 'notes'],
  fields: [EMP, { name: 'date', label: 'Date', type: 'date', default: today, required: true },
    { name: 'status', label: 'Status', options: [{ value: 'PRESENT', label: 'Present' }, { value: 'ABSENT', label: 'Absent' }, { value: 'HALF', label: 'Half day' }, { value: 'LEAVE', label: 'On leave' }], default: 'PRESENT' },
    { name: 'check_in', label: 'Check-in', type: 'time' }, { name: 'check_out', label: 'Check-out', type: 'time' }, { name: 'notes', label: 'Notes' }],
  toolbar: [{ label: 'Mark all present today', run: (api, reload) => api.post('attendance/bulk/', { date: today(), status: 'PRESENT' }).then((r) => { alert(`${r.data.created} attendance entries created.`); reload(); }) }],
};
export const leaveCfg = {
  title: 'Leave Applications', endpoint: 'leaves', editRoles: ['HR'],
  columns: ['employee_name', 'leave_type_name', 'from_date', 'to_date', 'days', 'status', 'reason'],
  fields: [EMP, { name: 'leave_type', label: 'Leave Type', lookup: 'leave-types', lookupLabel: 'name', required: true },
    { name: 'from_date', label: 'From', type: 'date', default: today, required: true }, { name: 'to_date', label: 'To', type: 'date', default: today, required: true },
    { name: 'reason', label: 'Reason' }],
  actions: [
    { label: 'Approve', show: (r) => r.status === 'PENDING', run: (api, r, reload) => api.post(`leaves/${r.id}/approve/`).then(reload) },
    { label: 'Reject', cls: 'del', show: (r) => r.status === 'PENDING', run: (api, r, reload) => api.post(`leaves/${r.id}/reject/`).then(reload) }],
};
export const payrollCfg = {
  title: 'Payroll', endpoint: 'payroll', editRoles: ['HR'],
  columns: ['month', 'employee_name', 'basic', 'allowances', 'deductions', 'unpaid_leave_days', 'net_pay', 'status', 'paid_on'],
  fields: [EMP, { name: 'month', label: 'Month (YYYY-MM)', required: true, default: () => today().slice(0, 7) },
    { name: 'basic', label: 'Basic', type: 'number' }, { name: 'allowances', label: 'Allowances', type: 'number', default: 0 },
    { name: 'deductions', label: 'Deductions', type: 'number', default: 0 }],
  toolbar: [{ label: 'Generate payroll for month…', run: (api, reload) => {
    const month = window.prompt('Month to generate (YYYY-MM)', today().slice(0, 7)); if (!month) return;
    return api.post('payroll/generate/', { month }).then((r) => { alert(`${r.data.created} payroll rows created (unpaid days are auto-deducted).`); reload(); }).catch((e) => alert(JSON.stringify(e.response?.data)));
  } }],
  actions: [
    { label: 'Process', show: (r) => r.status === 'DRAFT', run: (api, r, reload) => api.post(`payroll/${r.id}/process/`).then(reload) },
    { label: 'Mark paid', show: (r) => r.status !== 'PAID', run: (api, r, reload) => api.post(`payroll/${r.id}/mark_paid/`).then(reload) }],
};
export const promotionCfg = {
  title: 'Promotions', endpoint: 'promotions', editRoles: ['HR'],
  columns: ['effective_date', 'employee_name', 'from_designation', 'to_designation', 'new_salary', 'remarks'],
  fields: [EMP, { name: 'effective_date', label: 'Effective date', type: 'date', default: today },
    { name: 'to_designation', label: 'New designation', required: true }, { name: 'new_salary', label: 'New monthly salary (optional)', type: 'number' },
    { name: 'remarks', label: 'Remarks' }],
};
export const performanceCfg = {
  title: 'Performance Reviews', endpoint: 'performance', editRoles: ['HR'],
  columns: ['employee_name', 'period', 'rating', 'comments'],
  fields: [EMP, { name: 'period', label: 'Period (e.g. 2026-27 H1)', required: true },
    { name: 'rating', label: 'Rating (1-5)', type: 'number', default: 3 },
    { name: 'reviewer', label: 'Reviewer', lookup: 'employees', lookupLabel: 'display_name' }, { name: 'comments', label: 'Comments', type: 'textarea' }],
};
export const documentCfg = {
  title: 'Employee Document Register', endpoint: 'employee-documents', editRoles: ['HR'],
  columns: ['employee_name', 'title', 'doc_type', 'reference_no', 'expiry_date', 'notes'],
  fields: [EMP, { name: 'title', label: 'Document title', required: true }, { name: 'doc_type', label: 'Type (ID proof, certificate…)' },
    { name: 'reference_no', label: 'Reference no.' }, { name: 'expiry_date', label: 'Expiry date', type: 'date' }, { name: 'notes', label: 'Notes' }],
};
