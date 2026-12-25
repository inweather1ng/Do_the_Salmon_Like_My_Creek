import matplotlib.dates as mdates
import matplotlib
import pandas as pd
from datetime import datetime,timezone,timedelta
from zoneinfo import ZoneInfo
import streamlit.components.v1 as components
import streamlit as st
import matplotlib.pyplot as plt
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import io

import csv
from reportlab.lib.pagesizes import letter
from reportlab.platypus import Image, SimpleDocTemplate, Spacer, Paragraph, Table,TableStyle
from reportlab.lib import colors
import seaborn as sns
import folium
from streamlit_folium import st_folium
import time
from reportlab.lib.styles import getSampleStyleSheet
import plotly.express as px
import smtplib
from email.message import EmailMessage
from profanity_check import predict,predict_prob
import streamlit.components.v1 as components
from folium.raster_layers import WmsTileLayer
qpcr=pd.read_csv("QPCR.csv")
st.markdown(
    """
<style>
/* Adjust the big number value size */
[data-testid="stMetricValue"] {
    font-size: 20px;
}
/* Adjust the label text size above the number */
[data-testid="stMetricLabel"] {
    font-size: 14px; /*  */
}
/* Adjust the delta text size below the number */
[data-testid="stMetricDelta"] {
    font-size:10px;
}
@media (min-width: 769px) {
    .st-key-mobile_nav { display: none; }
}
[data-testid="stToolbarActions"], [data-testid="stMainMenu"] { display: none !important; }
</style>
""",
    unsafe_allow_html=True,
)
CDEC_STATION_ID = "LCN"  # Lincoln (Placer Co., CAL FIRE RAWS via CA DWR CDEC) — 8.9 mi N of Dry Creek
CDEC_LAT, CDEC_LON = 38.882000, -121.272000
def fetch_cdec_24h():
        """Fetch last 24 hours of hourly weather from CA DWR CDEC station LCN (no API key required)."""
    now_pt = datetime.now(ZoneInfo("America/Los_Angeles"))
    start_date = (now_pt - timedelta(days=2)).strftime("%Y-%m-%d")
    end_date = (now_pt + timedelta(days=1)).strftime("%Y-%m-%d")
    params = urlencode({
        "Stations": CDEC_STATION_ID,
        "SensorNums": "2,4,9,26",  # 2=Rain(in), 4=AirTemp(F), 9=Wind(mph), 26=SolarRad(W/m2)
        "dur_code": "H",
        "Start": start_date,
        "End": end_date,
    })
        url = f"https://cdec.water.ca.gov/dynamicapp/req/CSVDataServlet?{params}"
    req = Request(url, headers={"User-Agent": "DryCreekDashboard/1.0"})
    with urlopen(req, timeout=10) as resp:
        text = resp.read().decode("utf-8", errors="ignore")
        by_time = {}
    for row in csv.DictReader(io.StringIO(text)):
        dt_str = (row.get("DATE TIME") or "").strip()
        val_str = (row.get("VALUE") or "").strip()
        snum = (row.get("SENSOR_NUMBER") or "").strip()
        if not dt_str or val_str in ("", "---", "-9999", "ART"):
            continue
        try:
            ts = datetime.strptime(dt_str, "%Y%m%d %H%M")
            val = float(val_str)
        except ValueError:
            continue
        rec = by_time.setdefault(ts, {"Time": ts})
        if snum == "4":
            rec["Air Temp (°C)"] = round((val - 32.0) * 5.0 / 9.0, 1)
            rec["Air Temp (°F)"] = round(val, 1)
        elif snum == "26":
            rec["Solar Radiation (W/m²)"] = round(val, 1)
        elif snum == "9":
            rec["Wind Speed (mph)"] = round(val, 1)
            rec["Wind Speed (m/s)"] = round(val * 0.44704, 1)
        elif snum == "2":
            rec["Rain Accum (in)"] = val
        df = pd.DataFrame(by_time.values())
        if df.empty:
        return df, None
    df = df.sort_values("Time").reset_index(drop=True)

    
    rain_24h = None
    if "Rain Accum (in)" in df.columns:
        rain_window = df.tail(25)["Rain Accum (in)"].dropna()
        if len(rain_window) >= 2:
            rain_24h = round(float(rain_window.diff().clip(lower=0).sum()), 2)

    return df.tail(24).reset_index(drop=True), rain_24h

        
    
    
@st.cache_data(ttl=1200)
#if "active_tab" not in st.session_state:
    #st.session_state.active_tab=0
# --- Data Processing ---
# Adjust filepath if necessary

    
def send_alerts(data):
    alert=None
    latest=data.iloc[-1]
    if latest['DO']<7 or latest['SPC']>500 or latest["Turbidity"]>10 or latest["Water Temp"]>25 or latest['PH']<6.5 or latest['PH']>8.5:
        alert=True
def censor(message):
    is_profane=predict([message])[0]
    prob = predict_prob([message])[0]
    if is_profane==1 or prob>0.8:
        return -1
    return message



# --- Helper Function for Plotly Interactive Shaded Threshold Zones ---
def pdf_download(miners_ravine,dry_creek,secret_ravine):
    params=["DO","SPC","Turbidity","PH","Water Temp"]
    sites=["Miners Ravine","Dry Creek","Secret Ravine"]
    param=st.selectbox(label="Choose a parameter",options=params)
    site=st.selectbox(label="Choose a site",options=sites)

    if param==""or site=="":
        st.warning("Command not recognized")
    else:

        text=[]

        finaldf=miners_ravine.copy()if site == "Miners Ravine" else (secret_ravine.copy() if site == "Secret Ravine" else dry_creek.copy())
        finaldf=finaldf.sort_values("Date")
        pdf=io.BytesIO()
        doc = SimpleDocTemplate(pdf,pagesize=letter,rightMargin=40,leftMargin=10)
        table_data=[["Date", f"{param} Value","Evaluation"]]
        for _,row in finaldf.iterrows():
            date_str = row['Date']
            val=row[param]
            if param=="DO":
                status="healthy" if val>7 else "suboptimal"
            elif param=="SPC":
                status="healthy" if val<300 else "suboptimal"
            elif param=="PH":
                status="healthy" if val>6.5 and val<8.5 else "suboptimal"
            elif param=="Turbidity":
                status="healthy" if val<10 else "suboptimal"
            else:
                status="healthy" if val>10 and val<20 else "suboptimal"
            table_data.append([date_str,val,status])
        avgval = finaldf[param].mean()
        minvl = finaldf[param].min()
        maxvL = finaldf[param].max()
        table_data.append(["average",round(avgval,2),""])
        table_data.append(["minimum",round(minvl,2),""])
        table_data.append(["maximum",round(maxvL,2),""])
        water_data = Table(table_data,colWidths=[120,100,100])
        water_data.setStyle(TableStyle([
    # Header Styling
    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#1A365D")), # Dark navy header
    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
    ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
    ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
    
    # Alternating row colors for the data rows (Rows 1 to length of data)
    ('BACKGROUND', (0, 1), (-1, -4), colors.HexColor("#F7FAFC")), 
    ('GRID', (0, 0), (-1, -4), 0.5, colors.lightgrey),
    
    # Summary Metrics Row Styling (Bottom 3 rows)
    ('LINEABOVE', (0, -3), (-1, -3), 1.5, colors.HexColor("#1A365D")), # Solid top boundary
    ('FONTNAME', (0, -3), (-1, -1), 'Helvetica-Bold'),
    ('BACKGROUND', (0, -3), (-1, -1), colors.HexColor("#EDF2F7")), # Light grey summary fill
    ('BOTTOMPADDING', (0, -3), (-1, -1), 6),
    ]))


        
            

        fig3,ax3=plt.subplots(figsize=(4,4))
        sns.lineplot(data=finaldf,x="Date",y=param,marker="o")
        ax3.tick_params(axis='x',labelsize=6)
        ax3.set_title(f"Data report for {param} over a {len(finaldf[param])} month period for the {site} site")
        img_buffer=io.BytesIO()
        fig3.savefig(img_buffer,format="png",bbox_inches="tight")
        img_buffer.seek(0)
        if param=="DO":
            thresholdstr="""Thresholds:

        Healthy: > 7.0 mg/L (Supports thriving aquatic life and salmonid requirements)

        Moderate Stress: 5.0 to 7.0 mg/L

        Critical / Hypoxia: < 5.0 mg/L (Causes severe stress or fish kills)"""
        elif param=="PH":
            thresholdstr="""Thresholds:

Healthy Basin Standard: 6.5 to 8.5 (Central Valley Regional Water Quality Control Board standard for inland surface waters)

Acidic Warning: < 6.5

Alkaline Warning: > 8.5"""
        elif param=="SPC":
            thresholdstr="""Natural Baseline: 100 to 300 µS/cm (Typical for Sierra foothill-fed valley streams)

Elevated Urban Impact: 300 to 500 µS/cm

Significant Runoff Pollution: > 500 µS/cm"""
        else:
            if param=="Turbidity":
                thresholdstr="""Clear / Base Flow: < 10 NTU

Moderate Runoff / Storm Impact: 10 to 50 NTU

Heavy Erosion / Storm Event: > 50 NTU"""
            else:
                thresholdstr="""Optimal Coldwater Habitat: < 18.0°C (64.4°F)

Elevated Stress Zone: 18.0°C – 21.0°C

High Thermal Stress: > 21.0°C (Significantly reduces oxygen-holding capacity)"""
            


        text.append(Image(img_buffer))
        y=len(finaldf)
        text.append(Paragraph(f"<b>Summary of Values over a {y} Month Period</b>"))
        text.append(Spacer(1,10))
        text.append(water_data)
        text.append(
            Paragraph(f"""Thresholds for {param}:<br/>
 {thresholdstr}""")
        )


        doc.build(text)
        pdf.seek(0)
        b=False
        st.download_button(label="Download report",data=pdf,file_name="Report.pdf")
        if st.button(label="View Preview"):
            b=not b
        if(b):
            st.write(f"Data report for {param} over a {len(finaldf[param])} month period for the {site} site")
            st.pyplot(fig3)
            st.space("small")
            st.markdown(f"Summary of values over a {y} Month Period")
            st.dataframe(table_data)
            st.write(thresholdstr)
        # fig3.savefig(img_buffer,format="png")



    
    
data=pd.read_csv("Waterquality.csv")
reqcols=["DO","SPC","Turbidity","Water Temp","PH","Site"]
# --- Main Layout ---
st.title("Dry Creek Water Quality Monitoring and Salmon Habitat Suitability")

miners_ravine = data[data["Site"] == "JBDC01"]
dry_creek = data[data["Site"] == "JBDC02"]
secret_ravine = data[data["Site"]=="JBDC03"]

tab_names=["Overview","Parameter deep dive", "Comparative analysis","Correlation analysis","PDF download","eDNA results","Feedback"]

if "jump_to" in st.session_state:
    st.session_state.nav=st.session_state.pop("jump_to")
selected_tab=st.sidebar.radio("Select Tab",tab_names,key="nav")
with st.container(key="mobile_nav"):
    st.radio("Select Tab",tab_names,horizontal=True,index=tab_names.index(selected_tab),key="m_nav",on_change=lambda: st.session_state.update(nav=st.session_state.m_nav))
#st.session_state.active_tab=tab_names.index(selected_tab)

    
# if not data.empty 
#and is_valid==True:


miners_ravine["Date"] = pd.to_datetime(miners_ravine["Date"], format="%m/%d/%Y")
dry_creek["Date"] = pd.to_datetime(dry_creek["Date"], format="%m/%d/%Y")
secret_ravine["Date"] = pd.to_datetime(secret_ravine["Date"], format="%m/%d/%Y")

def on_tab_change():
    tab=selection
    st.session_state.active_tab=tab_names.index(tab)
if selected_tab=="Overview":
    st.space(size="small")
    st.caption("If on mobile, click on the chevron (>>) on the top left to navigate app.")
    st.markdown("""Most recent water quality data for the Dry Creek watershed. Monitoring includes 5 different physiochemical parameters and 2 eDNA parameters. 
    **Our physiochemical parameters are**: Dissolved Oxygen(DO), Conductivity(SPC), Turbidity, Water temperature, and pH.""")
    st.markdown("Our eDNA parameters we sample for are Benthic macroinvertebrates and New Zealand Mudsnails ")
    
    st.header(f"Most Recent Data Points, as of {miners_ravine['Date'].iloc[-1].month_name()} {miners_ravine['Date'].iloc[-1].year} ")
    st.subheader("Miners Ravine")
    if not miners_ravine.empty:
        latest_row = miners_ravine.iloc[-1]
        latest_do = latest_row["DO"]
        latest_cond = latest_row["SPC"]
        latest_ph = latest_row["PH"]
        latest_turbidity=latest_row["Turbidity"]
        latest_temp=latest_row['Water Temp']

        col1, col2, col3, col4,col5 = st.columns(5)
        with col1:
            do_healthy = (
                "Healthy > 7 (mg/l)"
                if latest_do >= 7
                else (
                    "Tolerable" if latest_do >= 5 and latest_do < 7 else "Stressed"
                )
            )
            color = (
            "normal"
            if latest_do >= 7
            else ("off" if latest_do >= 5 and latest_do < 7 else "inverse")
            )
            st.metric(
            label="Dissolved Oxygen",
            value=f"{latest_do} mg/L",
            delta=do_healthy,
            delta_color=color,
            )

        with col2:
            cond_healthy = (
            "Healthy <300 "
                if latest_cond <= 300
                else (
                    "Moderate(300-500)"
                    if latest_cond > 300 and latest_cond <= 500
                    else "Stressed(>500)"
                )
            )
            color2 = (
                "normal"
                if latest_cond <= 300
                else (
                    "off"
                    if latest_cond > 300 and latest_cond <= 500
                    else "inverse"
                )
            )
            st.metric(
                label="Conductivity",
                value=f"{latest_cond} µS/cm",
                delta=cond_healthy,
                delta_color=color2,
            )
        with col3:
            ph_healthy = (
                "Normal: 6.5-8.5"
                if latest_ph >= 6.5 and latest_ph<=8.5
                else (
                    "Alkali" if latest_ph >= 8.5  else "Acidic"
                )
            )
            color = (
                "normal"
                if latest_ph >= 6.5 and latest_ph<=8.5
                else "inverse"
            )
            st.metric(
                label="PH",
                value=f"{latest_ph}",
                delta=ph_healthy,
                delta_color=color,
            )
        with col4:
            t_healthy = (
                "Clear <10NTU"
                if latest_turbidity <=10
                else (
                    "Cloudy" if latest_turbidity <= 50  else "Opaque"
                )
            )
            color = (
                "normal"
                if latest_turbidity <= 10
                else ("off" if latest_turbidity <= 50  else "inverse")
            )
            st.metric(
                label="Turbidity",
                value=f"{latest_turbidity} NTU",
                delta=t_healthy,
                delta_color=color,
            )
        with col5:
            temp_healthy=(
                "Healthy For the Salmon egg Incubation"
                if latest_temp<=13
                else("Healthy for salmon spawning" if latest_temp<14 else ("Unhealthy for Spawning, healthy for juveniles" if latest_temp<=16 else("Stressful" if latest_temp <=20 else("High Risk"))))
            )
            color=(
                "normal"if latest_temp>=0 and latest_temp<=16 else"inverse"
            )
            st.metric(
                label="Water temperature",
                value=f"{latest_temp} degrees celsius",
                delta=temp_healthy,
                delta_color=color
            )
    st.space(size="medium")
    st.subheader("Saugstad Park")
    colors=[]
    if not dry_creek.empty:
        latest_row = dry_creek.iloc[-1]
        latest_do = latest_row["DO"]
        latest_cond = latest_row["SPC"]
        latest_ph = latest_row["PH"]
        latest_turbidity=latest_row["Turbidity"]
        latest_temp=latest_row['Water Temp']

        col1, col2, col3, col4,col5 = st.columns(5)
        with col1:
            do_healthy = (
                "Healthy > 7 (mg/l)"
                if latest_do >= 7
                else (
                    "Tolerable" if latest_do >= 5 and latest_do < 7 else "Stressed"
                )
            )
            color = (
                "normal"
                if latest_do >= 7
                else ("off" if latest_do >= 5 and latest_do < 7 else "inverse")
            )
            st.metric(
                label="Dissolved Oxygen",
                value=f"{latest_do} mg/L",
                delta=do_healthy,
                delta_color=color,
            )

        with col2:
            cond_healthy = (
                "Healthy <300 "
                if latest_cond <= 300
                else (
                    "Moderate(300-500)"
                    if latest_cond > 300 and latest_cond <= 500
                    else "Stressed(>500)"
                )
            )
            color2 = (
                "normal"
                if latest_cond <= 300
                else (
                    "off"
                    if latest_cond > 300 and latest_cond <= 500
                    else "inverse"
                )
            )
            st.metric(
                label="Conductivity",
                value=f"{latest_cond} µS/cm",
                delta=cond_healthy,
                delta_color=color2,
            )
        with col3:
            ph_healthy = (
                "Normal: 6.5-8.5"
                if latest_ph >= 6.5 and latest_ph<=8.5
                else (
                    "Alkali" if latest_ph >= 8.5  else "Acidic"
                )
            )
            color = (
                "normal"
                if latest_ph >= 6.5 and latest_ph<=8.5
                else "inverse"
            )
            st.metric(
                label="PH",
                value=f"{latest_ph}",
                delta=ph_healthy,
                delta_color=color,
            )
        with col4:
            t_healthy = (
                "Clear <10NTU"
                if latest_turbidity <=10
                else (
                    "Cloudy" if latest_turbidity <= 50  else "Opaque"
                )
            )
            color = (
                "normal"
                if latest_turbidity <= 10
                else ("off" if latest_turbidity <= 50  else "inverse")
            )
            st.metric(
                label="Turbidity",
                value=f"{latest_turbidity} NTU",
                delta=t_healthy,
                delta_color=color,
            )
        with col5:
            temp_healthy=(
                "Healthy For the Salmon egg Incubation"
                if  latest_temp<=13.5
                else("Healthy for salmon spawning" if latest_temp<14 else ("Unhealthy for Spawning, healthy for juveniles" if latest_temp<=16 else("Healthy for Adult Salmon" if latest_temp <=20 else("High Risk"))))
            )
            color=(
                "normal"if latest_temp<=16 else"inverse"
            )
            st.metric(
                label="Water temperature",
                value=f"{latest_temp} degrees celsius",
                delta=temp_healthy,
                delta_color=color
            )
    st.space("small")
    st.subheader("Secret Ravine")
    
    if not secret_ravine.empty:
        latest_row = secret_ravine.iloc[-1]
        latest_do = latest_row["DO"]
        latest_cond = latest_row["SPC"]
        latest_ph = latest_row["PH"]
        latest_turbidity=latest_row["Turbidity"]
        latest_temp=latest_row['Water Temp']

        col1, col2, col3, col4,col5 = st.columns(5)
        with col1:
            do_healthy = (
                "Healthy > 7 (mg/l)"
                if latest_do >= 7
                else (
                    "Tolerable" if latest_do >= 5 and latest_do < 7 else "Stressed"
                )
            )
            color = (
                "normal"
                if latest_do >= 7
                else ("off" if latest_do >= 5 and latest_do < 7 else "inverse")
            )
            st.metric(
                label="Dissolved Oxygen",
                value=f"{latest_do} mg/L",
                delta=do_healthy,
                delta_color=color,
            )

        with col2:
            cond_healthy = (
                "Healthy <300 "
                if latest_cond <= 300
                else (
                    "Moderate(300-500)"
                    if latest_cond > 300 and latest_cond <= 500
                    else "Stressed(>500)"
                )
            )
            color2 = (
                "normal"
                if latest_cond <= 300
                else (
                    "off"
                    if latest_cond > 300 and latest_cond <= 500
                    else "inverse"
                )
            )
            st.metric(
                label="Conductivity",
                value=f"{latest_cond} µS/cm",
                delta=cond_healthy,
                delta_color=color2,
            )
        with col3:
            ph_healthy = (
                "Normal: 6.5-8.5"
                if latest_ph >= 6.5 and latest_ph<=8.5
                else (
                    "Alkali" if latest_ph >= 8.5  else "Acidic"
                )
            )
            color = (
                "normal"
                if latest_ph >= 6.5 and latest_ph<=8.5
                else "inverse"
            )
            st.metric(
                label="PH",
                value=f"{latest_ph}",
                delta=ph_healthy,
                delta_color=color,
            )
        with col4:
            t_healthy = (
                "Clear <10NTU"
                if latest_turbidity <=10
                else (
                    "Cloudy" if latest_turbidity <= 50  else "Opaque"
                )
            )
            color = (
                "normal"
                if latest_turbidity <= 10
                else ("off" if latest_turbidity <= 50  else "inverse")
            )
            st.metric(
                label="Turbidity",
                value=f"{latest_turbidity} NTU",
                delta=t_healthy,
                delta_color=color,
            )
        with col5:
            temp_healthy=(
                "Healthy For the Salmon egg Incubation"
                if  latest_temp<=13
                else("Healthy for salmon spawning" if latest_temp<14 else ("Unhealthy for Spawning, healthy for juveniles" if latest_temp<=16 else("Healthy for Adult salmon" if latest_temp <=20 else("High Risk"))))
            )
            color=(
                "normal" if latest_temp<=16 else"inverse"
            )
            st.metric(
                label="Water temperature",
                value=f"{latest_temp} degrees celsius",
                delta=temp_healthy,
                delta_color=color
            )
    miners_lat=miners_ravine.iloc[-1]
    dry_lat=dry_creek.iloc[-1]
    sr_lat=secret_ravine.iloc[-1]
    miners_ravine_health = miners_lat['DO']>7 and miners_lat['PH'] > 6.5 and miners_lat['PH']<8.5 and miners_lat['Turbidity']<25 and miners_lat['Water Temp']<18 and miners_lat["SPC"]<300
    dry_creek_health = dry_lat['DO']>7 and dry_lat['PH'] > 6.5 and dry_lat['PH']<8.5 and dry_lat['Turbidity']<25 and dry_lat['Water Temp']<18 and dry_lat["SPC"]<300
    
    sr_health = sr_lat['DO']>7 and sr_lat['PH'] > 6.5 and sr_lat['PH']<8.5 and sr_lat['Turbidity']<25 and sr_lat['Water Temp']<18 and sr_lat["SPC"]<300
    if miners_ravine_health:
        miners_status = "Healthy"
    else:
        miners_status = "Stressed"
    if dry_creek_health:
        dry_status="Healthy"
    else:
        dry_status="Stressed"
    if sr_health:
        sr_status="Healthy"
    else:
        sr_status="Stressed"
    
    row=secret_ravine.iloc[-1]
    hoursom,minute=map(int,str(row["Start"]).split(':'))
    local_dt=datetime(
        row["Date"].year,
        row["Date"].month,
        row['Date'].day,
        hoursom,
        minute,
        tzinfo=ZoneInfo("America/Los_Angeles"),
    )
    mapdata = pd.DataFrame(
    {
        "latitude": [38.752945, 38.742738, 38.759216],
        "longitude": [-121.241526, -121.284156, -121.256444],
        "label": ["Miners Ravine", "Saugstad park", "Secret Ravine"],
        "fill": [
            "green" if miners_status == "Healthy" else "red",
            "green" if dry_status == "Healthy" else "red",
            "green" if sr_status == "Healthy" else "red",
        ],
        "health_status": [miners_status, dry_status, sr_status],
        "site": [
            "Miners Ravine at Orivetto Drive",
            "Dry Creek at Saugstad",
            "Secret Ravine near Confluence",
        ],
        }
    )
    wms_time=(
        local_dt.astimezone(timezone.utc).replace(minute=0,second=0).strftime("%Y-%m-%dT%H:%M:%SZ")
    )



    # st.title("Dry creek water quality monitoring Site map")
    st.header("This is a map of our three sampling sites along the Dry Creek Watershed.")
    st.write("Click on a point to view data by parameter for that site")


  


    # 1. Convert secret_ravine's local Date + Start ("10:38") from Pacific Time to UTC (rounded to the hour)




# 2. Fetch IEM's archived 24h MRMS PNG + world file (.wld) for that exact UTC hour




# 3. Render map with timestamped accumulation overlay + your 3 creek sites
    m = folium.Map(location=[38.815, -121.265], zoom_start=11)




    for idx, row in mapdata.iterrows():
        folium.CircleMarker(
            location=[row["latitude"], row["longitude"]],
            color=row["fill"],
            fill=True,
            fill_color=row["fill"],
            tooltip=f"{row['label']} status: {row['health_status']}",
            fill_opacity=0.8,
        ).add_to(m)
    cdec_df, rain_24h = pd.DataFrame(), None
    try:
        cdec_df, rain_24h = fetch_cdec_24h()
    except Exception as e:
        st.caption(f"Live CA DWR CDEC weather temporarily unavailable ({e}).")

    def _latest_val(df, col):
        if col not in df.columns:
            return None
        s = df[col].dropna()
        return s.iloc[-1] if not s.empty else None

    if not cdec_df.empty:
        air_c = _latest_val(cdec_df, "Air Temp (°C)")
        air_f = _latest_val(cdec_df, "Air Temp (°F)")
        sol_w = _latest_val(cdec_df, "Solar Radiation (W/m²)")
        wnd_ms = _latest_val(cdec_df, "Wind Speed (m/s)")
        wnd_mph = _latest_val(cdec_df, "Wind Speed (mph)")
        updated_str = cdec_df["Time"].iloc[-1].strftime("%b %d, %I:%M %p")
        wx_tip = (
            f"<b>CA DWR CDEC {CDEC_STATION_ID} — Lincoln (Live Weather)</b><br/>"
            f"Updated: {updated_str} PT<br/>"
            f"Air Temp: {f'{air_c:.1f} °C ({air_f:.0f} °F)' if air_c is not None else 'N/A'}<br/>"
            f"Solar Radiation: {f'{sol_w:.0f} W/m²' if sol_w is not None else 'N/A'}<br/>"
            f"Wind Speed: {f'{wnd_ms:.1f} m/s ({wnd_mph:.0f} mph)' if wnd_ms is not None else 'N/A'}<br/>"
            f"24h Rainfall: {f'{rain_24h:.2f} in' if rain_24h is not None else 'N/A'}"
        )
    else:
        wx_tip = f"<b>CA DWR CDEC {CDEC_STATION_ID} — Lincoln Weather Station</b><br/>Live feed temporarily unavailable."

    folium.Marker(
        location=[CDEC_LAT, CDEC_LON],
        tooltip=wx_tip,
        icon=folium.Icon(color="blue", icon="cloud", prefix="fa"),
    ).add_to(m)
    folium.LayerControl().add_to(m)
    map_out = st_folium(m, height=400, width=700, )

    

    
    

    if map_out and  map_out.get("last_object_clicked"):
        clicked_lat=map_out["last_object_clicked"]['lat']
        match=mapdata[abs(mapdata['latitude']-clicked_lat)<0.001].dropna()
        if not match.empty and match.iloc[0]["site"]:
            st.session_state.jump_to="Parameter deep dive"
            st.session_state.deep_dive_site = match.iloc[0]["site"]
            st.session_state.scroll_to_top = True
            st.rerun()
    st.caption("Click a sampling site to see its charts. Green = latest sample healthy, red = something needs attention, blue cloud = live CA DWR weather station.")

    if not cdec_df.empty:
        st.subheader("Live Local Weather & 24-Hour History (CA DWR CDEC — Lincoln LCN)")
        st.caption(
            "Live hourly sensors from CA DWR CDEC station LCN (Lincoln, Placer Co. — 8.9 mi N, elev. 200 ft; CAL FIRE RAWS). "
            "Solar radiation and air temperature drive daily creek warming and photosynthesis-driven DO swings; "
            "wind increases surface aeration, and 24-hour rainfall helps explain storm-runoff turbidity spikes."
        )
        w1, w2, w3, w4 = st.columns(4)
        w1.metric("Air Temperature", f"{air_c:.1f} °C ({air_f:.0f} °F)" if air_c is not None else "N/A")
        w2.metric("Solar Radiation", f"{sol_w:.0f} W/m²" if sol_w is not None else "N/A")
        w3.metric("Wind Speed", f"{wnd_ms:.1f} m/s ({wnd_mph:.0f} mph)" if wnd_ms is not None else "N/A")
        w4.metric("24h Rainfall", f"{rain_24h:.2f} in" if rain_24h is not None else "N/A")

        wc1, wc2 = st.columns(2)
        with wc1:
            if "Air Temp (°C)" in cdec_df.columns and cdec_df["Air Temp (°C)"].notna().any():
                fig_air = px.line(cdec_df, x="Time", y="Air Temp (°C)", markers=True, title="Last 24h Air Temperature (°C)")
                st.plotly_chart(fig_air, use_container_width=True)
        with wc2:
            if "Solar Radiation (W/m²)" in cdec_df.columns and cdec_df["Solar Radiation (W/m²)"].notna().any():
                fig_sol = px.line(cdec_df, x="Time", y="Solar Radiation (W/m²)", markers=True, title="Last 24h Solar Radiation (W/m²)")
                st.plotly_chart(fig_sol, use_container_width=True)

    


        

    
    
    # st.map(mapdata,latitude="latitude",longitude="longitude")
    # st.pydeck_chart(
    #     pydeck.Deck(
    #         initial_view_state=pydeck.ViewState(
    #             latitude=38.752,
    #             longitude=-121.24,
    #             zoom=15
    #         ),
    #         layers=[
    #             pydeck.Layer(
    #                 type="ScatterplotLayer",
    #                 data=mapdata,
    #                 get_position="[longitude,latitude]",
    #                 get_radius=50,
    #                 get_fill_color="fill",
    #                 pickable=True
                    
                    



    #             ),
    #             pydeck.Layer(
    #                 type="GeoJSON"
    #             )s
    #         ],
    #         tooltip={"html": """<b>Site:</b> {label}<br/><b>Health:</b> {healthy}
    #          <br/><b>Dissolved Oxygen:</b> {DO} mg/L<br/>
    #          <b>PH value</b> {PH}""",
    #          }
            
            

    #     )
    # )


elif selected_tab=="Parameter deep dive":
    x = st.selectbox(label="Select a site",options=["Dry Creek at Saugstad","Miners Ravine at Orivetto Drive","Secret Ravine near Confluence"],key="deep_dive_site")
    if st.session_state.pop("scroll_to_top", False):
        components.html("""<script>
            const main = window.parent.document.querySelector('[data-testid="stMain"]');
            if (main) { main.scrollTo(0, 0); }
            window.parent.scrollTo(0, 0);
        </script>""", height=0)
    site=dry_creek if x=="Dry Creek at Saugstad" else(miners_ravine if x=="Miners Ravine at Orivetto Drive" else secret_ravine)
    #if site==dry_creek:
        #st.image()
    #elif site==miners_ravine:
        #st.image()
    #else:
        #st.image()
    site=site.copy()
    site.sort_values('Date')
    fig=px.scatter(
        site,
        x=site['Date'],
        y=site['Water Temp'],
        labels={"Date":"Date","Water Temp":"Water Temp"}
    )
    fig.update_traces(marker=dict(color="#8B4513",opacity=1,size=16,symbol="circle")
                     
                     )
    fig.update_layout(
            yaxis_range=[0,30],
            xaxis=dict(tickformat="%m/%d/%Y"),
            shapes=[
                dict(xref="paper",yref="y",x0=0,x1=1,y0=0,y1=13,fillcolor="#005500",opacity=0.5,layer="below",line_width=0),
                dict(xref="paper",yref="y",x0=0,x1=1,y0=13,y1=14,fillcolor="#00AA00",opacity=0.5,layer="below",line_width=0),
                dict(xref="paper",yref="y",x0=0,x1=1,y0=14,y1=16,fillcolor="#00DE00",opacity=0.5,layer="below",line_width=0),
                dict(xref="paper",yref="y",x0=0,x1=1,y0=16,y1=18,fillcolor="#00FF00",opacity=0.5,layer="below",line_width=0),
                dict(xref="paper",yref="y",x0=0,x1=1,y0=18,y1=21,fillcolor="yellow",opacity=0.5,layer="below",line_width=0),
                dict(xref="paper",yref="y",x0=0,x1=1,y0=21,y1=30,fillcolor="red",opacity=0.5,layer="below",line_width=0)

            ]
        )
    chart=st.plotly_chart(fig,use_container_width=True,selection_mode="points",key=f"{site} Water Temperature",on_select="rerun")

    if chart and chart.get('selection',{}).get('points'):
        point=chart['selection']['points'][0]
        if point.get('y')>20:
            temp_healthy="Too warm for Salmon survival"
        
        elif point.get('y')>16:
            temp_healthy="Upper limit for Juveniles"
        else:
            if point.get('y')>14:
                temp_healthy="Helathy for spawning"
            elif point.get('y')<14:
                temp_healthy="Healthy for Salmon egg incubation period"
        st.info(f"Date: {point.get('x')} Water Temperature: {point.get('y')}, {temp_healthy}")
    st.markdown("""**Water Temperature**
    

What it measures: The thermal condition of the water body.

Why it matters: Temperature controls metabolic rates in aquatic life and directly dictates Dissolved Oxygen saturation levels. Elevated temperatures often result from lack of riparian tree canopy or warm urban stormwater runoff.

Thresholds:
<div style="display: flex; flex-direction: column; gap: 8px; margin-top: 8px;">
    <div style="display: flex; align-items: center; gap: 10px;">
        <span style="min-width: 16px; height: 16px; background-color: rgba(0, 85, 0, 0.5); border: 1px solid #005500; border-radius: 3px; display: inline-block;"></span>
        <span><strong>Salmon egg incubation:</strong> &lt; 13.0°C</span>
    </div>
    <div style="display: flex; align-items: center; gap: 10px;">
        <span style="min-width: 16px; height: 16px; background-color: rgba(0, 170, 0, 0.5); border: 1px solid #005500; border-radius: 3px; display: inline-block;"></span>
        <span><strong>Salmon Spawning:</strong> &lt; 14.0°C</span>
    </div>
    <div style="display: flex; align-items: center; gap: 10px;">
        <span style="min-width: 16px; height: 16px; background-color: rgba(0, 222, 0, 0.5); border: 1px solid #005500; border-radius: 3px; display: inline-block;"></span>
        <span><strong>Juvenile Salmon:</strong> &lt; 16.0°C</span>
    </div>
    <div style="display: flex; align-items: center; gap: 10px;">
        <span style="min-width: 16px; height: 16px; background-color: rgba(0, 255, 0, 0.5); border: 1px solid #005500; border-radius: 3px; display: inline-block;"></span>
        <span><strong>Adult Salmon:</strong> &lt; 18.0°C</span>
    </div>
    <div style="display: flex; align-items: center; gap: 10px;">
        <span style="min-width: 16px; height: 16px; background-color: rgba(255, 255, 0, 0.5); border: 1px solid #005500; border-radius: 3px; display: inline-block;"></span>
        <span><strong>Stressful:</strong>18.0 - 21.0°C</span>
    </div>
    <div style="display: flex; align-items: center; gap: 10px;">
        <span style="min-width: 16px; height: 16px; background-color: rgba(255, 8.585, 0, 0.5); border: 1px solid #005500; border-radius: 3px; display: inline-block;"></span>
        <span><strong>Too Warm For Salmon:</strong> &gt; 21.0°C</span>
    </div>
</div>








""",unsafe_allow_html=True)
    fig4=px.scatter(
            site,
            x=site['Date'],
            y=site['DO'],
            labels={"Date":"Date","DO":"DO"}
        )
    fig4.update_traces(
    marker=dict(color="#8B4513",opacity=1,size=16,symbol="circle")

        )
    fig4.update_layout(
    yaxis_range=[4,14],
    xaxis=dict(tickformat="%m/%d/%Y"),
    shapes=[
            dict(xref="paper",yref="y",x0=0,x1=1,y0=4,y1=5,fillcolor="red",opacity=0.5,layer="below",line_width=0),
            dict(xref="paper",yref="y",x0=0,x1=1,y0=5,y1=7,fillcolor="yellow",opacity=0.5,layer="below",line_width=0),
            dict(xref="paper",yref="y",x0=0,x1=1,y0=7,y1=14,fillcolor="green",opacity=0.5,layer="below",line_width=0)

        ]
        )
    chart=st.plotly_chart(fig4,use_container_width=True,selection_mode="points",key=f"{x} DO",on_select='rerun')

    if chart and chart.get('selection',{}).get('points'):
        point=chart['selection']['points'][0]
        if point.get('y')<7:
            do_healthy="stressed"
        else:
            do_healthy="healthy"
        st.info(f"Date: {point.get('x')}, Dissolved Oxygen level: {point.get('y')}, {do_healthy}")
    st.markdown("""**Dissolved Oxygen**

What it measures: The amount of gaseous oxygen dissolved in the water, essential for fish and aquatic organisms to breathe.

Why it matters: As water temperature rises, its capacity to hold oxygen drops. Low DO indicates organic pollution, excessive algae decomposition, or stagnant water.

Thresholds:

🟩 Healthy: > 7.0 mg/L (Supports thriving aquatic life and salmonid requirements)

🟨 Moderate Stress: 5.0 to 7.0 mg/L

🟥 Critical / Hypoxia: < 5.0 mg/L (Causes severe stress or fish kills)





""")
    st.space("small")
        


    fig5=px.scatter(
            site,
            x=site['Date'],
            y=site['SPC'],
            labels={"Date":"Date","SPC":"SPC"}
        )
    fig5.update_traces(marker=dict(color="#8B4513",opacity=1,size=16,symbol="circle")

        )
    fig5.update_layout(
    yaxis_range=[0,600],
    xaxis=dict(tickformat="%m/%d/%Y"),
    shapes=[
            dict(xref="paper",yref="y",x0=0,x1=1,y0=0,y1=300,fillcolor="green",opacity=0.5,layer="below",line_width=0),
            dict(xref="paper",yref="y",x0=0,x1=1,y0=300,y1=500,fillcolor="yellow",opacity=0.5,layer="below",line_width=0),
            dict(xref="paper",yref="y",x0=0,x1=1,y0=500,y1=600,fillcolor="red",opacity=0.5,layer="below",line_width=0)

        ]
        )
    chart=st.plotly_chart(fig5,use_container_width=True,selection_mode="points",key=f"{x} SPC",on_select="rerun")

    if chart and chart.get('selection',{}).get('points'):
        point=chart['selection']['points'][0]
        if point.get('y')>300:
            spc_healthy="High"
        else:
            spc_healthy="Healthy"
        st.info(f"Date: {point.get('x')}, Conductivity level: {point.get('y')}, {spc_healthy}")
    st.markdown("""**Electrical Conductivity or Specific Conductance**
    
What it measures: The ability of water to pass an electrical current, directly proportional to the concentration of dissolved ions (salts, minerals, and urban runoff pollutants).

Why it matters: High conductivity spikes during dry weather can indicate illicit discharges, failing septic systems, or excessive road salt/fertilizer wash.

Thresholds:

🟩Natural Baseline: 100 to 300 µS/cm (Typical for Sierra foothill-fed valley streams)

🟨Elevated Urban Impact: 300 to 500 µS/cm

🟥Significant Runoff Pollution: > 500 µS/cm





""",unsafe_allow_html=False)
    st.space("small")
        

    st.space("small")
    fig6=px.scatter(
    site,
    x=site['Date'],
    y=site['PH'],
    labels={"Date":"Date","PH":"PH"}
        )
    fig6.update_traces(marker=dict(color="#8B4513",opacity=1,size=16,symbol="circle")

        )
    fig6.update_layout(
    yaxis_range=[4,10],
    xaxis=dict(tickformat="%m/%d/%Y"),
    shapes=[
            dict(xref="paper",yref="y",x0=0,x1=1,y0=4,y1=6.5,fillcolor="red",opacity=0.5,layer="below",line_width=0),
            dict(xref="paper",yref="y",x0=0,x1=1,y0=6.5,y1=8.5,fillcolor="green",opacity=0.5,layer="below",line_width=0),
            dict(xref="paper",yref="y",x0=0,x1=1,y0=8.5,y1=10,fillcolor="red",opacity=0.5,layer="below",line_width=0)

        ]
        )
    chart=st.plotly_chart(fig6,use_container_width=True,selection_mode="points",key=f"{x} PH",on_select="rerun")

    if chart and chart.get('selection',{}).get('points'):
        point=chart['selection']['points'][0]
        if point.get('y')<6.5:
            ph_healthy="acidic"
        
        elif point.get('y')>8.5:
            ph_healthy="Alkali"
        else:
            ph_healthy="healthy"
        st.info(f"Date: {point.get('x')} PH: {point.get('y')}, {ph_healthy}")
    st.markdown("""**PH:**

What it measures: The logarithmic measure of hydrogen ion concentration, indicating how acidic or basic the water is on a scale of 0 to 14.

Why it matters: Extreme pH levels (too acidic or too basic) can release toxic heavy metals from sediments into the water column and damage fish gills.

Thresholds:

🟩 Healthy Basin Standard: 6.5 to 8.5 (Central Valley Regional Water Quality Control Board standard for inland surface waters)

🟥Acidic Warning: < 6.5

🟥Alkaline Warning: > 8.5







""",unsafe_allow_html=False)
    st.space("small")
        
    fig7=px.scatter(
        site,
        x=site['Date'],
        y=site['Turbidity'],
        labels={"Date":"Date","Turbidity":"Turbidity"}
        )
    fig7.update_traces(marker=dict(color="#8B4513",opacity=1,size=16,symbol="circle")

        )
    fig7.update_layout(
    yaxis_range=[0,100],
    xaxis=dict(tickformat="%m/%d/%Y"),
        shapes=[
                dict(xref="paper",yref="y",x0=0,x1=1,y0=0,y1=10,fillcolor="green",opacity=0.5,layer="below",line_width=0),
                dict(xref="paper",yref="y",x0=0,x1=1,y0=10,y1=50,fillcolor="yellow",opacity=0.5,layer="below",line_width=0),
                dict(xref="paper",yref="y",x0=0,x1=1,y0=50,y1=100,fillcolor="red",opacity=0.5,layer="below",line_width=0)

            ]
        )
    chart=st.plotly_chart(fig7,use_container_width=True,selection_mode="points",key="{x} Turbidity",on_select="rerun")

    if chart and chart.get('selection',{}).get('points'):
        point=chart['selection']['points'][0]
        if point.get('y')>50:
            turb_healthy="Turbid"
        
        elif point.get('y')>10:
            turb_healthy="medium"
        else:
            turb_healthy="healthy"
        st.info(f"Date: {point.get('x')} Turbidity: {point.get('y')}, {turb_healthy}")
    st.markdown("""**Turbidity**

*What it measures:* Water clarity and the amount of suspended sediments (soil, silt, organic matter, and microscopic organisms) scattering light.

Why it matters: High turbidity blocks sunlight needed by aquatic plants and can clog fish gills or smother benthic macroinvertebrate habitats.

Turbidity can also be benificial in moderation as salmon use storm-related higher turbidity events to migrate upstream while avoiding predators.

Thresholds:

🟩 Clear / Base Flow: < 10 NTU

🟨 Moderate Runoff / Storm Impact: 10 to 50 NTU

🟥   Heavy Erosion / Storm Event: > 50 NTU






""",unsafe_allow_html=False)
    st.space("small")
        


    
    fig8=px.line(site,x=site["Date"],y=site["Air Temp"],markers=True,labels={"Date":"date","Air Temp":"Air Temp"})
    fig8.update_traces(
        line=dict(color="brown"),marker=dict(color="#8B4513",opacity=1,size=8,symbol="circle")
    )
    fig.update_layout(yaxis_range=[0,30],xaxis=dict(tickformat="%m/%d/%Y"))
    chart=st.plotly_chart(fig8,use_container_width=True,selection_mode="points",key=f"{x} Air Temperature",on_select="rerun")
    if chart and chart.get('selection',{}).get('points'):
        point=chart['selection']['points'][0]
        st.info(f"Date: {point.get('x')} Air Temoerature: {point.get('y')}")
    st.markdown("""**Air temperature** 
    What it measures: Air temperature measures if the air is hot or cold

    Why it matters: Air temperature directly correlates with water temperature, making it key for parameters like Dissolved Oxygen""")

    st.subheader("Full Data report")
    st.dataframe(site)
    
                
    
    
    
        



    

elif selected_tab=="Comparative analysis":
    st.subheader("Comparative Parameter analysis")
    param=st.selectbox(
        label="Select a parameter",
        options={
            "DO":"DO",
            "SPC":"SPC",
            "PH":"PH",
            "Turbidity":"Turbidity",
            "Water Temp":"Water Temp"
        },
        index=0

    )
    matplotlib.use('Agg')
    fig,ax=plt.subplots()
    
    ax1=ax.twinx()
    y1=miners_ravine[["Date",param]]
    y1=y1.sort_values(['Date'])
    y2=dry_creek[["Date",param]]
    y2=y2.sort_values(['Date'])

    sns.lineplot(data=y1,x='Date',y=param,marker="o",color="blue",ax=ax,label="Miners Ravine")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    if len(param)==2:
        if param=="DO":
            ax.set_ylim(5,14)
            ax1.set_ylim(5,14)
            ax.axhspan(5,6,color="red")
            ax.axhspan(6,7,color="yellow")
            ax.axhspan(7,14,color="green")

        else:
            ax.set_ylim(3,9)
            ax1.set_ylim(3,9)
            ax.axhspan(3,6.5,color="red")
            ax.axhspan(6.5,8.5,color="green")
            ax.axhspan(8.5,9,color="red")
    elif len(param)==3:
        ax.set_ylim(100,300)
        ax1.set_ylim(100,300)
        ax.axhspan(0,200,color="green")
        ax.axhspan(200,300,color="yellow")
    elif param=="Turbidity":
        ax.set_ylim(0,50)
        ax1.set_ylim(0,50)
        ax.axhspan(0,10,color="green")
        ax.axhspan(10,50,color="yellow")
        
    elif param=="Water Temp":
        ax.set_ylim(0,30)
        ax1.set_ylim(0,30)
        ax.axhspan(0,18,color="green")
        ax.axhspan(18,30,color="red")
    
    ax1.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))


    
    sns.lineplot(data=y2,x="Date",y=param,marker="o",color="gray",ax=ax1,label="Dry Creek")
    fig.legend()
    st.pyplot(fig)
    
    if len(param)==2:
        if param=="DO":
            dodiff = [miners_ravine.iloc[n]['DO']-dry_creek.iloc[n]['DO'] for n in range(len(miners_ravine))]
            for idx,val in enumerate(dodiff):
                if abs(val)>1:
                    txt="lower" if val<1 else "higher"
                    st.info(f"""There is a significant difference in DO from Miners Ravine to dry creek, miners ravine's DO is {abs(round(val,2))} {txt} during
                    {miners_ravine['Date'].iloc[idx].month_name()}""")
                elif abs(val) > 0.5:
                    st.info(f"There is a slight difference in DO values during {miners_ravine['Date'].iloc[idx].month_name}, keep looking out for bigger changes") 
            st.markdown("""**DO**

        What it measures: The amount of gaseous oxygen dissolved in the water, essential for fish and aquatic organisms to breathe.

        Why it matters: As water temperature rises, its capacity to hold oxygen drops. Low DO indicates organic pollution, excessive algae decomposition, or stagnant water.

        Thresholds:

        Healthy: > 7.0 mg/L (Supports thriving aquatic life and salmonid requirements)

        Moderate Stress: 5.0 to 7.0 mg/L

        Critical / Hypoxia: < 5.0 mg/L (Causes severe stress or fish kills)

        """)
        else:
            st.markdown("""**PH: **

What it measures: The logarithmic measure of hydrogen ion concentration, indicating how acidic or basic the water is on a scale of 0 to 14.

Why it matters: Extreme pH levels (too acidic or too basic) can release toxic heavy metals from sediments into the water column and damage fish gills.

Dry Creek Thresholds:

Healthy Basin Standard: 6.5 to 8.5 (Central Valley Regional Water Quality Control Board standard for inland surface waters)

Acidic Warning: < 6.5

Alkaline Warning: > 8.5""")

    elif len(param)==3:
        st.markdown("""**Electrical Conductivity or Specific Conductance**
            
        What it measures: The ability of water to pass an electrical current, directly proportional to the concentration of dissolved ions (salts, minerals, and urban runoff pollutants).
        
        Why it matters: High conductivity spikes during dry weather can indicate illicit discharges, failing septic systems, or excessive road salt/fertilizer wash.
        
        Dry Creek Thresholds:
        
        Natural Baseline: 100 to 300 µS/cm (Typical for Sierra foothill-fed valley streams)
        
        Elevated Urban Impact: 300 to 500 µS/cm
        
        Significant Runoff Pollution: > 500 µS/cm""")


    elif param=="Turbidity":
        st.markdown("""**Turbidity**
        
        *What it measures:* Water clarity and the amount of suspended sediments (soil, silt, organic matter, and microscopic organisms) scattering light.
        
        Why it matters: High turbidity blocks sunlight needed by aquatic plants and can clog fish gills or smother benthic macroinvertebrate habitats.
        
        Dry Creek Thresholds:
        
        Clear / Base Flow: < 10 NTU
        
        Moderate Runoff / Storm Impact: 10 to 50 NTU
        
        Heavy Erosion / Storm Event: > 50 NTU""")
        
    elif param=="Water Temp":
        st.markdown("""**Water Temperature**
       
       What it measures: The thermal condition of the water body.
       
       Why it matters: Temperature controls metabolic rates in aquatic life and directly dictates Dissolved Oxygen saturation levels. Elevated temperatures often result from lack of riparian tree canopy or warm urban stormwater runoff.
       
       Dry Creek Thresholds:
       
       Optimal Coldwater Habitat: < 18.0°C (64.4°F)
       
       Elevated Stress Zone: 18.0°C – 21.0°C
       
       High Thermal Stress: > 21.0°C (Significantly reduces oxygen-holding capacity)""")
    
elif selected_tab=="Correlation analysis":
    st.title("Correlation analysis between parameters")
    x=st.multiselect(
        label="Select two parameters to compare",options={"DO":"DO",
                                                          "SPC":"SPC","Turbidity":"Turbidity","PH":"PH","Water Temp":"Water Temp","Air Temp":"Air Temp"
                                                          },max_selections=2,default=["DO","Water Temp"]
    )
    if len(x)!=2:
        st.warning("Please select 2 parameters")
    if len(x)==2:
        p1,p2=x
        miners=miners_ravine.copy()
        miners['Site Name']="Miners Ravine"
        dry=dry_creek.copy()
        dry['Site Name']="Dry Creek"
        new=pd.concat([miners,dry])
        fig2,ax2=plt.subplots()
        sns.scatterplot(data=new,x=p1,y=p2,hue="Site Name",ax=ax2)
        st.pyplot(fig2)
        minerscorr=miners_ravine[p1].corr(miners_ravine[p2])
        dry_creekcorr=dry_creek[p1].corr(dry_creek[p2])
        
        if abs(minerscorr)>0.7:
            txt="Strong"
        elif abs(minerscorr)>0.4:
            txt="medium"
        else:
            txt="weak"
        if abs(dry_creekcorr)>0.7:
            txt2="Strong"
        elif abs(dry_creekcorr)>0.4:
            txt2="medium"
        else:
            txt2="weak"
        if minerscorr<0:
            sign="Negative"
        else:
            sign="Positive"
        if dry_creekcorr>0:
            sign2="Positive"
        else:
            sign2="Negative"
        col1,col2=st.columns(2)
        st.info("Small sample size, correlations may not represent actual relationships")
        with col1:
            st.metric(value=minerscorr,label="Correlation coefficient(r) for miners ravine site",delta=txt+","+sign,delta_color="normal" if abs(minerscorr)>0.7 else "inverse")
        with col2:
            st.metric(value=dry_creekcorr,label="Correlation coefficient(r) for dry creek site",delta=txt2+","+sign2,delta_color="normal" if abs(dry_creekcorr)>0.7 else "inverse")
elif selected_tab=="PDF download":

        pdf_download(miners_ravine,dry_creek,secret_ravine)
elif selected_tab=="eDNA results":
    st.title("Environmental DNA (eDNA) Analysis")
    st.subheader("New Zealand Mudsnails")
    st.write("Sampling technique used: qPCR")
    st.markdown("**Significance:** The New Zealand Mudsnail is a tiny, highly invasive freshwater snail that reproduces rapidly by cloning, outcompeting native species and disrupting aquatic food webs.")
    col1,col2=st.columns(2)
    with col1:
        st.metric(
            label="New Zealand Mudsnail Samples, August 2026",
            value="0 Replications Detected",
            delta="First Sample",
            delta_color="normal"
        )
    with col2:
        st.metric(
            label="New Zealand Mudsnail Samples, September 2026",
            value="0 Replications Detected",
            delta="No change",
            delta_color="normal"
        )
    st.header("Benthic Macroinvertebrates (BMI)")
    st.write("Sampling technique used: Metabarcoding")
    st.markdown("**Significance** BMI are bottom-dwelling aquatic insects and organisms whose community diversity and pollution tolerance serve as key biological indicators of stream health.")
    st.metric(label="BMI Samples",value="In Process")
    st.space("large")
    st.dataframe(data={"eDNA type:":["NZMS","BMI"],"Lab Partner":["Jonah Ventures Laboratory"," UCSC CaleDNA Program"]})
elif selected_tab=="Feedback":
    st.header("Feedback or Question Portal")
    st.write("Enter feedback as to how this dashboard can be improved or questions that are stuck in your head!")
    with st.form(key="Form",clear_on_submit=True):
        message=st.text_area(label="Enter Your message!")
        submit=st.form_submit_button(label="Submit Feedback")
        if submit:
            if not message.strip():
                st.error("Enter is a message")
            else:
                if censor(message)==-1:
                    st.error("Message was flagged")
                else:
                    
                    try:
                        
                        msg = EmailMessage()
                        display="Anonymous community member"
                        msg.set_content(f"From {display}: \n\n {message}")
                        
                        user_email = st.secrets['EMAIL_USER']
                        user_pass=st.secrets['USER_PASS']
                        adress=st.secrets['EMAIL']
                        
                        msg['From']=user_email
                        msg['To']=adress
                        print("set up path")
                        with smtplib.SMTP_SSL('smtp.gmail.com',465) as smtp:
                            smtp.login(user_email,user_pass)
                            
                            smtp.send_message(msg)
                        st.success("Submitted and Registered")
                    except Exception as e:
                        st.error(f"Encountered {e} while sending message")













        

    
        


    
