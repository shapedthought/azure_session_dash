import streamlit as st
import requests
import urllib3
import pandas as pd
import pendulum
import plotly.express as px
from pydantic import BaseModel
from typing import List
from protected_vm_report_model import ProtectedVMReportModel

# --- Configuration & Setup ---
st.set_page_config(page_title="Veeam Session Dashboard", layout="wide")
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


# --- Pydantic Models ---
class VeeamAuthResponse(BaseModel):
    access_token: str

class SessionResult(BaseModel):
    id: str
    type: str
    status: str
    executionStartTime: str

class SessionModel(BaseModel):
    results: List[SessionResult]

class Resource(BaseModel):
    id: str
    name: str
    displayName: str
    resourceGroupName: str
    resourceType: str
    regionId: str
    regionName: str
    subscriptionId: str
    subscriptionName: str

class Rates(BaseModel):
    totalDataBytes: int
    readDataBytes: int
    processedDataBytes: int
    transferredDataBytes: int
    processingRateBytesPerSecond: int

class Run(BaseModel):
    jobSessionId: str
    status: str
    startTime: str
    endTime: str
    rates: Rates

class ProtectedItemResult(BaseModel):
    resource: Resource
    runs: List[Run]
    successCount: int
    failureCount: int
    protectedRegionsCount: int

class ProtectedItemModel(BaseModel):
    totalCount: int
    results: List[ProtectedItemResult]

# --- Helper & API Functions ---

@st.cache_data(ttl=3500)
def authenticate(vb_address, username, password):
    """Authenticates with the Veeam API and returns the access token."""
    full_url = f"https://{vb_address}/api/oauth2/token"
    auth_body = {"grant_type": "password", "username": username, "password": password}
    headers = {'Content-Type': 'application/x-www-form-urlencoded'}
    try:
        response = requests.post(full_url, data=auth_body, headers=headers, verify=False)
        if response.status_code == 200:
            return VeeamAuthResponse(**response.json()).access_token
        st.error(f"Authentication Failed (Status {response.status_code}): {response.text}")
        return None
    except requests.exceptions.RequestException as e:
        st.error(f"An error occurred during authentication: {e}")
        return None

@st.cache_data(ttl=600)
def get_job_sessions(vb_address, token):
    """Fetches job session data from the Veeam API for the last 7 days."""
    # Calculate 7 days ago using pendulum
    seven_days_ago = pendulum.now('UTC').subtract(days=7).format('YYYY-MM-DDTHH:mm:ss') + 'Z'
    print(seven_days_ago)
    
    session_url = f"https://{vb_address}/api/v8/jobSessions"
    headers = {'Authorization': f'Bearer {token}', 'Accept': 'application/json'}
    params = {'FromUtc': seven_days_ago}
    
    try:
        response = requests.get(session_url, headers=headers, params=params, verify=False)
        if response.status_code == 200:
            return SessionModel(**response.json()).results
        st.error(f"Failed to fetch session data (Status {response.status_code}): {response.text}")
        return None
    except requests.exceptions.RequestException as e:
        st.error(f"An error occurred while fetching sessions: {e}")
        return None

@st.cache_data(ttl=600)
def get_protected_vms(vb_address, token):
    """Fetches ALL protected VM data from the Veeam API."""
    vm_url = f"https://{vb_address}/api/v8/protectedItem/virtualMachines"
    headers = {'Authorization': f'Bearer {token}', 'Accept': 'application/json'}
    try:
        response = requests.get(vm_url, headers=headers, verify=False)
        if response.status_code == 200:
            return ProtectedVMReportModel(**response.json()).results
        st.error(f"Failed to fetch protected VM data (Status {response.status_code}): {response.text}")
        return None
    except requests.exceptions.RequestException as e:
        st.error(f"An error occurred while fetching protected VMs: {e}")
        return None

def get_protected_items_details(vb_address, token, all_sessions):
    """Filters sessions and fetches detailed protected item data, capturing all fields."""
    if not all_sessions:
        return pd.DataFrame()

    all_protected_items_flat = []
    headers = {'Authorization': f'Bearer {token}', 'Accept': 'application/json'}
    progress_bar = st.progress(0, text="Fetching protected item details...")

    for i, session in enumerate(all_sessions):
        url = f"https://{vb_address}/api/v8/jobSessions/{session.id}/protectedItems"
        try:
            response = requests.get(url, headers=headers, verify=False)
            if response.status_code == 200:
                protected_data = ProtectedItemModel(**response.json())
                if protected_data.totalCount > 0:
                    for item in protected_data.results:
                        # Flatten the nested structure into a single dictionary per run
                        for run in item.runs:
                            flat_record = {
                                **{f'resource_{key}': val for key, val in item.resource.model_dump().items()},
                                **{f'run_{key}': val for key, val in run.model_dump(exclude={'rates'}).items()},
                                **{f'rates_{key}': val for key, val in run.rates.model_dump().items()},
                                'item_success_count': item.successCount,
                                'item_failure_count': item.failureCount,
                                'original_session_id': session.id,
                                'original_session_type': session.type
                            }
                            all_protected_items_flat.append(flat_record)
        except (requests.exceptions.RequestException, ValueError): # Catch request and JSON parsing errors
            pass
        progress_bar.progress((i + 1) / len(all_sessions), text=f"Fetching details for session {i+1}/{len(all_sessions)}...")

    progress_bar.empty()
    return pd.DataFrame(all_protected_items_flat)


# --- Main App ---

st.title("📊 Veeam Protected Items Dashboard")

if 'logged_in' not in st.session_state:
    st.session_state.logged_in = False

with st.sidebar:
    st.header("Login")
    with st.form("login_form"):
        vb_address = st.text_input("Veeam Server Address", value=st.session_state.get('vb_address', '10.1.0.11'))
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Login")

        if submitted:
            token = authenticate(vb_address, username, password)
            if token:
                st.session_state.logged_in = True
                st.session_state.auth_token = token
                st.session_state.vb_address = vb_address
                st.rerun()

if not st.session_state.get('logged_in'):
    st.info("Please log in using the form in the sidebar.")
    st.stop()

# --- Logged-in view ---

st.success("Successfully logged in!")
with st.sidebar:
    if st.button("Logout"):
        for key in st.session_state.keys():
            del st.session_state[key]
        st.rerun()
    st.markdown("---")
    


st.header("Protected Virtual Machines")

with st.spinner("Fetching protected virtual machines..."):
    protected_vms = get_protected_vms(st.session_state.vb_address, st.session_state.auth_token)

if protected_vms:
    vm_records = []
    for vm in protected_vms:
        record = {
            "name": vm.name,
            "osType": vm.osType,
            "lastBackup": vm.lastBackup,
            "regionName": vm.regionName,
            "resourceGroup.name": vm.resourceGroup.name,
            "subscription.name": vm.subscription.name,
            "totalSizeInGB": vm.totalSizeInGB,
            "vmSize": vm.vmSize,
        }
        vm_records.append(record)

    df_vms = pd.DataFrame(vm_records)

    # --- Data Enhancement ---
    # Calculate hours since last backup (kept for telemetry)
    df_vms['lastBackup'] = pd.to_datetime(df_vms['lastBackup'], errors='coerce')
    now = pd.Timestamp.now(tz='UTC')
    df_vms['hoursSinceLastBackup'] = (df_vms['lastBackup'] - now).dt.total_seconds() / 3600
    df_vms['hoursSinceLastBackup'] = df_vms['hoursSinceLastBackup'].round(2)

    st.markdown("### Protected Virtual Machines Data")
    st.dataframe(df_vms, use_container_width=True)
    
    # ===========================================
    # 🖥️ VM-SPECIFIC VISUALIZATIONS
    # ===========================================
    
    st.subheader("🖥️ VM Analytics & Insights")
    
    col1, col2 = st.columns(2)
    
    with col1:
        # VM Size Distribution
        if 'totalSizeInGB' in df_vms.columns and df_vms['totalSizeInGB'].notna().any():
            st.markdown("**📊 VM Size Distribution**")
            fig_vm_size = px.histogram(df_vms, x='totalSizeInGB', nbins=15,
                                     title='Distribution of VM Sizes',
                                     labels={'totalSizeInGB': 'VM Size (GB)', 'count': 'Number of VMs'})
            fig_vm_size.update_layout(height=350)
            st.plotly_chart(fig_vm_size, use_container_width=True)
    
    with col2:
        # Hours Since Last Backup
        if 'hoursSinceLastBackup' in df_vms.columns and df_vms['hoursSinceLastBackup'].notna().any():
            st.markdown("**⏰ Hours Since Last Backup**")
            fig_backup_age = px.histogram(df_vms, x='hoursSinceLastBackup', nbins=15,
                                        title='Hours Since Last Backup Distribution',
                                        labels={'hoursSinceLastBackup': 'Hours Since Last Backup', 'count': 'Number of VMs'})
            fig_backup_age.update_layout(height=350)
            st.plotly_chart(fig_backup_age, use_container_width=True)
    
    # OS Type Distribution
    if 'osType' in df_vms.columns and df_vms['osType'].notna().any():
        col1, col2 = st.columns(2)
        
        with col1:
            st.markdown("**🖥️ Operating System Distribution**")
            os_counts = df_vms['osType'].value_counts()
            fig_os = px.pie(values=os_counts.values, names=os_counts.index,
                          title='VM Operating System Distribution')
            fig_os.update_layout(height=400)
            st.plotly_chart(fig_os, use_container_width=True)
        
        with col2:
            st.markdown("**🌍 VMs by Region**")
            region_counts = df_vms['regionName'].value_counts()
            fig_region_vm = px.bar(x=region_counts.index, y=region_counts.values,
                                 title='Virtual Machines by Region',
                                 labels={'x': 'Region', 'y': 'Number of VMs'})
            fig_region_vm.update_layout(height=400, xaxis_tickangle=-45)
            st.plotly_chart(fig_region_vm, use_container_width=True)
    
    # VM Size vs Backup Age Scatter
    if all(col in df_vms.columns for col in ['totalSizeInGB', 'hoursSinceLastBackup']):
        if df_vms[['totalSizeInGB', 'hoursSinceLastBackup']].notna().any().any():
            st.markdown("**💾 VM Size vs Backup Recency**")
            fig_scatter_vm = px.scatter(df_vms, x='totalSizeInGB', y='hoursSinceLastBackup',
                                      color='osType', size='totalSizeInGB',
                                      title='VM Size vs Hours Since Last Backup',
                                      labels={'totalSizeInGB': 'VM Size (GB)', 'hoursSinceLastBackup': 'Hours Since Last Backup'},
                                      hover_data=['name', 'regionName'])
            fig_scatter_vm.update_layout(height=450)
            st.plotly_chart(fig_scatter_vm, use_container_width=True)
    
    st.markdown("---")

else:
    st.info("No protected virtual machines found.")

st.header("Protected Item Details")

with st.spinner("Step 1/2: Fetching all job sessions..."):
    sessions = get_job_sessions(st.session_state.vb_address, st.session_state.auth_token)

if sessions:
    st.write("Step 2/2: Fetching protected item details for relevant sessions...")
    df_full = get_protected_items_details(st.session_state.vb_address, st.session_state.auth_token, sessions)

    if not df_full.empty:
        st.markdown("### High-Level Overview")
        total_items = df_full['resource_name'].nunique()
        total_runs = len(df_full)
        successful_runs = len(df_full[df_full['run_status'] == 'Success'])
        failed_runs = len(df_full[df_full['run_status'] == 'Failure'])
        error_runs = len(df_full[df_full['run_status'] == 'Error'])
        success_rate = (successful_runs / total_runs) * 100 if total_runs > 0 else 0
        total_data_gb = (df_full['rates_transferredDataBytes'].sum() / (1024**3))

        col1, col2, col3, col4, col5 = st.columns(5)
        col1.metric(label="Total Protected Items", value=total_items)
        col2.metric(label="Success Rate", value=f"{success_rate:.1f}%")
        col3.metric(label="Total Data Transferred (GB)", value=f"{total_data_gb:,.2f}")
        col4.metric(label="Failed Runs", value=failed_runs, delta_color="inverse")
        col5.metric(label="Error Runs", value=error_runs, delta_color="inverse")
        st.markdown("---")
        
        # ===========================================
        # 🎨 COMPREHENSIVE VISUALIZATION SECTION 🎨
        # ===========================================
        
        st.header("📈 Interactive Analytics & Visualizations")
        
        # Prepare data for plotting
        df_plot = df_full.copy()
        df_plot['run_startTime'] = pd.to_datetime(df_plot['run_startTime'], errors='coerce')
        df_plot['run_endTime'] = pd.to_datetime(df_plot['run_endTime'], errors='coerce')
        df_plot['duration_minutes'] = (df_plot['run_endTime'] - df_plot['run_startTime']).dt.total_seconds() / 60
        df_plot['rates_transferredDataGB'] = df_plot['rates_transferredDataBytes'] / (1024**3)
        df_plot['rates_processingRateMBps'] = df_plot['rates_processingRateBytesPerSecond'] / (1024**2)
        
        # Add date-based columns for time series
        df_plot['date'] = df_plot['run_startTime'].dt.date
        df_plot['hour'] = df_plot['run_startTime'].dt.hour
        df_plot['day_of_week'] = df_plot['run_startTime'].dt.day_name()
        
        # ========================================
        # 🔥 TIME SERIES PLOTS
        # ========================================
        
        st.subheader("⏰ Time Series Analytics")
        
        col1, col2 = st.columns(2)
        
        with col1:
            st.markdown("**📊 Success Rate Trends Over Time**")
            # Daily success rate calculation
            daily_stats = df_plot.groupby('date').agg({
                'run_status': ['count', lambda x: (x == 'Success').sum()]
            }).round(2)
            daily_stats.columns = ['total_runs', 'successful_runs']
            daily_stats['success_rate'] = (daily_stats['successful_runs'] / daily_stats['total_runs'] * 100).round(1)
            daily_stats = daily_stats.reset_index()
            
            if len(daily_stats) > 1:
                fig_success = px.line(daily_stats, x='date', y='success_rate',
                                    title='Daily Success Rate Trend',
                                    labels={'success_rate': 'Success Rate (%)', 'date': 'Date'},
                                    markers=True)
                fig_success.update_layout(height=400)
                st.plotly_chart(fig_success, use_container_width=True)
            else:
                st.info("Need more data points for trend analysis")
        
        with col2:
            st.markdown("**💾 Data Transfer Volume Trends**")
            daily_transfer = df_plot.groupby('date').agg({
                'rates_transferredDataGB': 'sum'
            }).round(2).reset_index()
            
            if len(daily_transfer) > 1:
                fig_transfer = px.bar(daily_transfer, x='date', y='rates_transferredDataGB',
                                    title='Daily Data Transfer Volume',
                                    labels={'rates_transferredDataGB': 'Data Transferred (GB)', 'date': 'Date'})
                fig_transfer.update_layout(height=400)
                st.plotly_chart(fig_transfer, use_container_width=True)
            else:
                st.info("Need more data points for trend analysis")
        
        # Processing Rate Over Time
        st.markdown("**⚡ Processing Rate Performance Timeline**")
        if 'rates_processingRateMBps' in df_plot.columns and df_plot['rates_processingRateMBps'].notna().any():
            fig_processing = px.scatter(df_plot, x='run_startTime', y='rates_processingRateMBps',
                                      color='run_status', size='rates_transferredDataGB',
                                      title='Processing Rate Performance Over Time',
                                      labels={'rates_processingRateMBps': 'Processing Rate (MB/s)',
                                             'run_startTime': 'Start Time'},
                                      hover_data=['resource_name', 'duration_minutes'])
            fig_processing.update_layout(height=500)
            st.plotly_chart(fig_processing, use_container_width=True)
        
        # ========================================
        # 📊 STATUS DISTRIBUTION CHARTS  
        # ========================================
        
        st.subheader("📊 Status Distribution Analysis")
        
        col1, col2, col3 = st.columns(3)
        
        with col1:
            st.markdown("**🥧 Overall Run Status Distribution**")
            status_counts = df_plot['run_status'].value_counts()
            fig_pie = px.pie(values=status_counts.values, names=status_counts.index,
                           title='Run Status Distribution',
                           color_discrete_map={'Success': '#00CC96', 'Failure': '#EF553B', 'Error': '#FFA15A'})
            fig_pie.update_layout(height=400)
            st.plotly_chart(fig_pie, use_container_width=True)
        
        with col2:
            st.markdown("**📈 Success Rate by Resource Group**")
            group_stats = df_plot.groupby('resource_resourceGroupName').agg({
                'run_status': ['count', lambda x: (x == 'Success').sum()]
            })
            group_stats.columns = ['total', 'successful']
            group_stats['success_rate'] = (group_stats['successful'] / group_stats['total'] * 100).round(1)
            group_stats = group_stats.reset_index().sort_values('success_rate', ascending=True)
            
            if len(group_stats) > 1:
                fig_group = px.bar(group_stats, x='success_rate', y='resource_resourceGroupName',
                                 orientation='h', title='Success Rate by Resource Group',
                                 labels={'success_rate': 'Success Rate (%)', 'resource_resourceGroupName': 'Resource Group'})
                fig_group.update_layout(height=400)
                st.plotly_chart(fig_group, use_container_width=True)
            else:
                st.info("Single resource group detected")
        
        with col3:
            st.markdown("**📊 Success Rate by Region**")
            region_stats = df_plot.groupby('resource_regionName').agg({
                'run_status': ['count', lambda x: (x == 'Success').sum()]
            })
            region_stats.columns = ['total', 'successful']
            region_stats['success_rate'] = (region_stats['successful'] / region_stats['total'] * 100).round(1)
            region_stats = region_stats.reset_index().sort_values('success_rate', ascending=False)
            
            if len(region_stats) > 1:
                fig_region = px.bar(region_stats, x='resource_regionName', y='success_rate',
                                  title='Success Rate by Region',
                                  labels={'success_rate': 'Success Rate (%)', 'resource_regionName': 'Region'})
                fig_region.update_layout(height=400, xaxis_tickangle=-45)
                st.plotly_chart(fig_region, use_container_width=True)
            else:
                st.info("Single region detected")
        
        # Histogram: Backup Duration Distribution
        if 'duration_minutes' in df_plot.columns and df_plot['duration_minutes'].notna().any():
            st.markdown("**⏱️ Backup Duration Distribution**")
            fig_duration = px.histogram(df_plot, x='duration_minutes', nbins=20,
                                      title='Distribution of Backup Durations',
                                      labels={'duration_minutes': 'Duration (minutes)', 'count': 'Number of Runs'},
                                      color='run_status')
            fig_duration.update_layout(height=400)
            st.plotly_chart(fig_duration, use_container_width=True)
        
        # ========================================
        # 🎯 PERFORMANCE ANALYTICS
        # ========================================
        
        st.subheader("🚀 Performance Analytics")
        
        # Merge VM size data if available
        if 'df_vms' in locals() and not df_vms.empty:
            # Try to match VMs by name
            df_with_vm_size = df_plot.merge(df_vms[['name', 'totalSizeInGB', 'vmSize', 'osType']], 
                                          left_on='resource_name', right_on='name', how='left', suffixes=('', '_vm'))
            
            col1, col2 = st.columns(2)
            
            with col1:
                if 'totalSizeInGB' in df_with_vm_size.columns and df_with_vm_size['totalSizeInGB'].notna().any():
                    st.markdown("**💾 VM Size vs Processing Performance**")
                    fig_scatter = px.scatter(df_with_vm_size, 
                                           x='totalSizeInGB', y='rates_processingRateMBps',
                                           color='run_status', size='rates_transferredDataGB',
                                           title='VM Size vs Processing Rate Performance',
                                           labels={'totalSizeInGB': 'VM Size (GB)', 'rates_processingRateMBps': 'Processing Rate (MB/s)'},
                                           hover_data=['resource_name', 'vmSize', 'duration_minutes'])
                    fig_scatter.update_layout(height=450)
                    st.plotly_chart(fig_scatter, use_container_width=True)
            
            with col2:
                if 'osType' in df_with_vm_size.columns and df_with_vm_size['osType'].notna().any():
                    st.markdown("**🖥️ Processing Rate by OS Type**")
                    fig_box_os = px.box(df_with_vm_size, x='osType', y='rates_processingRateMBps',
                                       title='Processing Rate Distribution by OS Type',
                                       labels={'osType': 'Operating System', 'rates_processingRateMBps': 'Processing Rate (MB/s)'})
                    fig_box_os.update_layout(height=450, xaxis_tickangle=-45)
                    st.plotly_chart(fig_box_os, use_container_width=True)
        
        # Processing Rate by Region (Box Plot)
        if df_plot['resource_regionName'].nunique() > 1:
            st.markdown("**🌍 Processing Rate by Region**")
            fig_box_region = px.box(df_plot, x='resource_regionName', y='rates_processingRateMBps',
                                  title='Processing Rate Distribution by Region',
                                  labels={'resource_regionName': 'Region', 'rates_processingRateMBps': 'Processing Rate (MB/s)'})
            fig_box_region.update_layout(height=400, xaxis_tickangle=-45)
            st.plotly_chart(fig_box_region, use_container_width=True)
        
        # ========================================
        # 🔥 HEATMAP ANALYSIS
        # ========================================
        
        if len(df_plot) > 20:  # Only show heatmap if we have sufficient data
            st.markdown("**🔥 Success Pattern Heatmap (Day vs Hour)**")
            
            # Create hour vs day success rate heatmap
            heatmap_data = df_plot.groupby(['day_of_week', 'hour']).agg({
                'run_status': ['count', lambda x: (x == 'Success').sum()]
            })
            heatmap_data.columns = ['total', 'successful']
            heatmap_data['success_rate'] = (heatmap_data['successful'] / heatmap_data['total'] * 100).round(1)
            heatmap_pivot = heatmap_data['success_rate'].reset_index().pivot(index='day_of_week', columns='hour', values='success_rate')
            
            # Reorder days properly
            day_order = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
            heatmap_pivot = heatmap_pivot.reindex([day for day in day_order if day in heatmap_pivot.index])
            
            if not heatmap_pivot.empty:
                fig_heatmap = px.imshow(heatmap_pivot, 
                                      title='Success Rate Heatmap: Day of Week vs Hour of Day',
                                      labels={'x': 'Hour of Day', 'y': 'Day of Week', 'color': 'Success Rate (%)'},
                                      aspect='auto', color_continuous_scale='RdYlGn')
                fig_heatmap.update_layout(height=400)
                st.plotly_chart(fig_heatmap, use_container_width=True)
        
        # ========================================
        # 📋 DETAILED DATA TABLE
        # ========================================
        
        st.markdown("---")
        st.markdown("### 📋 Detailed Protected Item Runs Data")
        st.dataframe(df_full, use_container_width=True)
        st.info(f"Displaying {len(df_full.columns)} available columns for {len(df_full)} protected item runs.")

    else:
        st.warning("Could not retrieve any protected item details.")

    with st.expander("Show All Raw Job Sessions"):
        st.dataframe(pd.DataFrame([s.model_dump() for s in sessions]), use_container_width=True)
else:
    st.warning("No job session data found or failed to fetch data.")