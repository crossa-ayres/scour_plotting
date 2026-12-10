import pandas as pd
import numpy as np 

import io
import warnings
from PIL import Image
import struct

warnings.simplefilter(action='ignore', category=FutureWarning)
import streamlit as st

import importlib
import inspect
import utils.plotting_utils.data_processing_utils as _dpu_mod
import utils.plotting_utils.plotting_utils as _plot_mod
import utils.plotting_utils.profile_utils as _profile_mod

# Streamlit (especially Streamlit Community Cloud after a git push) can keep an
# older copy of these helper modules in memory while the page itself is new,
# which shows up as "unexpected keyword argument" errors. Reload them on every
# run (dependency order) so the page and the helpers always match.
_dpu_mod = importlib.reload(_dpu_mod)
_plot_mod = importlib.reload(_plot_mod)
_profile_mod = importlib.reload(_profile_mod)

from utils.plotting_utils.plotting_utils import generate_figure

from utils.plotting_utils.data_processing_utils import create_Mainfigure, generate_pier_scour_df, draw_abutments, draw_riprap, abutment_face_stations, find_abutment_ids, parse_slope
from utils.plotting_utils.profile_utils import create_profile_figure

# Inputs this page passes to the profile drawing code. If the deployed
# profile_utils.py does not accept them, the repository holds an older copy.
_PROFILE_INPUTS_NEEDED = ("match_stations", "centerline_riprap", "side_slope", "centerline_note")
_profile_params = inspect.signature(_profile_mod._create_profile_impl).parameters
PROFILE_MISSING_INPUTS = [k for k in _PROFILE_INPUTS_NEEDED if k not in _profile_params]

st.set_page_config(layout='wide')



# Set the title and description of the Streamlit app
#st.set_page_config(page_title="Generate Scour Plots", layout="wide")

st.title("Generate Scour Plots")
st.subheader("This application generates scour plots based on the provided scour data and recurrence intervals.")
st.write("Please upload the scour data file (scour_data.csv) in CSV format.")
st.write("*This file is created by the scour worksheet by clicking the 'Generate Scour Data for Plotting' button and is saved in the same folder as the scour workbook.")
# Set the page configuration
with st.sidebar:
    st.header("File Upload")
    st.subheader("Please upload the scour data file.")
    bridge_data = st.file_uploader("Choose a file")
    st.divider()
    #yes no dropdown for lateral stability

    lateral_stability = st.selectbox(
                            "Is the channel laterally stable?",
                            ("No","Yes")
                            )
    st.divider()
    cs_condition_mc = st.selectbox("Apply Clear Water or Live Bed Contraction Scour to Main Channel?", ("LB", "CW"))
    st.divider()
    smooth_gl = st.selectbox("Apply smoothing to ground line? If no, the smoothing coefficient is not applicable.", ("No","Yes"))
    line_smoothing_coeff = st.sidebar.number_input(
                            "Line Smoothing Coefficient",
                            min_value=0.0,
                            max_value=10.0,
                            value=(0.5),step = 0.05 # default range
                            )
    st.divider()
    
    pier_scourCone_shift = st.sidebar.number_input(
                            "Scour Cone Slope Scaler",
                            min_value=0.1,
                            max_value=2.0,
                            value=(0.8),step = 0.05 # default range
                            )
    scourCone_elev_shift = st.sidebar.number_input(
                            "Scour Cone Elevation Shift (ft)",
                            min_value=-30.0,
                            max_value=30.0,
                            value=(0.0),step = 0.25 # default range
                            )
    
    left_tieIn_shift = st.sidebar.number_input(
                            "Left Local Scour Tie-In Shift (ft)",
                            min_value=-50,
                            max_value=50,
                            value=(0),step = 1 # default range
                            )
    right_tieIn_shift = st.sidebar.number_input(
                            "Right Local Scour Tie-In Shift (ft)",
                            min_value=-50,
                            max_value=50,
                            value=(0),step = 1 # default range
                            )
    st.divider()
    left_abut_shift = st.sidebar.number_input(
                            "Left Contraction Scour Tie-In Shift (ft)",
                            min_value=-50,
                            max_value=50,
                            value=(0),step = 1 # default range
                            )
    left_abut_match = st.sidebar.number_input(
                            "Left Abutment Scour Tie-In Shift (ft)",
                            min_value=-50,
                            max_value=50,
                            value=(0),step = 1 # default range
                            )
    
    right_abut_shift = st.sidebar.number_input(
                            "Right Contraction Scour Tie-In Shift (ft)",
                            min_value=-50,
                            max_value=50,
                            value=(0),step = 1 # default range
                            )
    right_abut_match = st.sidebar.number_input(
                            "Right Abutment Scour Tie-In Shift (ft)",
                            min_value=-50,
                            max_value=50,
                            value=(0),step = 1 # default range
                            )
    st.divider()
    fig_width = st.sidebar.number_input(
                            "Figure Width (in)",
                            min_value=-50,
                            max_value=50,
                            value=(15),step = 1 # default range
                            )
    fig_height = st.sidebar.number_input(
                            "Figure Height (in)",
                            min_value=-50,
                            max_value=50,
                            value=(5),step = 1 # default range
                            )
    h_scale = st.sidebar.selectbox(
                            "Horizontal Scale (1 in = ft)",
                            ["Auto", 1, 2, 3, 4, 5, 6, 10, 20, 30, 40, 50, 60, 100, 200, 300, 400, 500, 600, 1000],
                            index=0,
                            help="Engineer's scale for stationing. Auto picks the smallest standard scale that fits the section in the figure width.")
    v_scale = st.sidebar.selectbox(
                            "Vertical Scale (1 in = ft)",
                            ["Auto", 0.5, 1, 2, 3, 4, 5, 6, 10, 20, 30, 40, 50, 60, 100],
                            index=0,
                            help="Engineer's scale for elevation. Auto picks the smallest standard scale that fits the section in the figure height.")
    font_scale = st.sidebar.slider(
                            "Figure Font Size (%)",
                            min_value=50, max_value=200, value=100, step=10,
                            help="Scales every label, call-out, dimension, legend, axis label and the title block. 100% is the standard drawing size; e.g. 150% makes all text 50% larger. The margins grow with the text so labels still fit.")
    st.sidebar.divider()
    fillet_in = st.sidebar.number_input(
                            "Deck-to-Abutment Fillet (in)",
                            min_value=0.0, max_value=60.0, value=12.0, step=1.0,
                            help="45-degree fillet where the deck soffit meets each abutment wall, e.g. 12 for a 12\" fillet. Use 0 for a square corner.")
    close_footings = st.sidebar.checkbox(
                            "Close footing tops", value=True,
                            help="Draws the top of each footing across the bottom of the stem so footings read as closed blocks.")
    st.sidebar.divider()
    draw_railing = st.sidebar.checkbox(
                            "Draw bridge railing", value=False,
                            help="Adds a generic railing (posts and rails) along the top of the bridge deck.")
    railing_height = 3.5
    railing_post_spacing = 8.0
    railing_rails = 2
    if draw_railing:
        railing_height = st.sidebar.number_input(
                            "Railing Height (ft)", min_value=0.5, max_value=15.0, value=3.5, step=0.25,
                            help="Height of the top rail above the top of deck, e.g. 3.5 ft (42 in).")
        railing_post_spacing = st.sidebar.number_input(
                            "Railing Post Spacing (ft)", min_value=1.0, max_value=100.0, value=8.0, step=0.5)
        railing_rails = st.sidebar.number_input(
                            "Number of Rails", min_value=1, max_value=6, value=2, step=1,
                            help="Top rail plus evenly spaced intermediate rails.")
    


# Generate scour data based on the flags
if bridge_data is not None:
    bridge_data = pd.read_csv(bridge_data) 
    structure_data = generate_pier_scour_df(bridge_data)

    
    
    st.divider()
    
    all_pile_elements=  structure_data[9]
    #find the number of rows in the pier data dict and write it to the streamlit app
    #delete all nan values from all_pile_elements and reset the index
    all_pile_elements = all_pile_elements.dropna().reset_index(drop=True)
    
    st.subheader("Bridge Deck Geometry Data:")
    
    bridge_low_chord= pd.DataFrame(structure_data[1])
   
    bridge_high_chord= pd.DataFrame(structure_data[2])
   
    ground_line= structure_data[3].dropna().reset_index(drop=True)
   
    scour_data_df=  structure_data[4].dropna().reset_index(drop=True)
    
   
    with st.expander("View Or Edit Scour Event Titles"):
        events= st.data_editor(pd.DataFrame(structure_data[6]).T).T.dropna().reset_index(drop=True)
   
    contraction_data= structure_data[7][:2]
    
    pile_data=  structure_data[8]
    
    
    all_pile_elements= structure_data[9]

    i=0
    
    
    events=events.to_numpy()
    with st.expander("View Or Edit Ground Line Station Shift"):
        offset_shift = st.number_input("Adjust stationing shift for groundline", min_value=-50, max_value=50, value=0, step=1)
    if offset_shift != 0:
        ground_line['Offset Station'] = ground_line['Offset Station'] + offset_shift

    with st.expander("View Or Edit Bridge Deck Station Shift"):
    
        deck_offset_left = st.number_input("Adjust Bridge Deck Left Station", min_value=-50.0, max_value=50.0, value=0.0, step=0.25)
        deck_offset_right = st.number_input("Adjust Bridge Deck Right Station", min_value=-50.0, max_value=50.0, value=0.0, step=0.25)

        bridge_low_chord.at[0,'Bent CL Sta'] += deck_offset_left
        bridge_low_chord.loc[bridge_low_chord.tail().index,'Bent CL Sta'] += deck_offset_right
        bridge_high_chord.at[0,'Bent CL Sta'] += deck_offset_left
        bridge_high_chord.loc[bridge_high_chord.tail().index,'Bent CL Sta'] += deck_offset_right
 
    with st.expander("View Or Edit Structure Information"):
        st.write("Use the table below to adjust the structure bent placement if needed. The Bent CL Sta values can be used to shift the piles left or right.")
        pier_data_dict=st.data_editor(pd.DataFrame(structure_data[0]).T).T

    with st.expander("View Or Edit WSE Data"):
        st.subheader("WSE Data:")
        wse_data= st.data_editor(pd.DataFrame(structure_data[5][:2]).T).T.dropna().reset_index(drop=True)
    
    #check box to enter sloping abutment data
    st.divider()
    draw_sloping_abutment = st.checkbox("Draw Sloping Abutments?")
    if draw_sloping_abutment:
        with st.expander("View Or Edit Sloping Abutment Data"):
            st.caption("Riprap is drawn HEC-23 style: a layer of constant thickness on the abutment slope, "
                       "a buried horizontal apron at the toe, and a filter layer underneath.")
            slope_hv = st.text_input("Abutment Slope (H:V)", value="2:1",
                                     help="Horizontal to vertical, e.g. 2:1, 2.5:1 or 1.5:1. Enter 0 (or flat) for no slope: "
                                          "the riprap is drawn as a straight blanket between the abutments at the Top of Slope "
                                          "Elevation, and the toe elevations and apron length are not used.")
            try:
                riprap_is_flat = parse_slope(slope_hv)[0] == 0
            except ValueError:
                riprap_is_flat = False
            if riprap_is_flat:
                st.info("No slope: riprap is drawn flat between the abutments at the top of slope (top of riprap) elevation. "
                        "Toe elevations and apron length are ignored.")
            rr_depth = st.number_input("Riprap Depth / Thickness (ft)", min_value=0.25, max_value=50.0, value=3.0, step=0.25,
                                       help="Measured perpendicular to the slope and vertically on the apron (2 x D50)")
            d50_in = st.number_input("Riprap D50 (in)", min_value=0.5, max_value=120.0, value=float(rr_depth*12/2), step=0.5,
                                     help="Median rock size. Shown in the call-out and used to size the drawn rocks. Default is half the riprap thickness.")
            apron_length = st.number_input("Apron Length (ft)", min_value=0.0, max_value=1000.0, value=10.0, step=0.5,
                                           help="Horizontal length of the apron from the toe of slope toward the channel")
            filter_thickness = st.number_input("Filter Thickness (ft)", min_value=0.0, max_value=10.0, value=0.5, step=0.25,
                                               help="Filter layer under the riprap. Use 0 to hide it.")
            filter_label = st.text_input("Filter Description", value="Filter",
                                         help="Text used in the filter call-out, e.g. Geotextile Filter or Granular Filter")
            show_riprap_dimensions = st.checkbox("Show riprap length dimensions", value=True,
                                                 help="Horizontal dimensions under the riprap: each slope and apron segment plus the overall length. Aprons that meet or overlap are dimensioned as one combined apron.")
            show_riprap_callouts = st.checkbox("Show elevation call-outs", value=True,
                                               help="Labels top of riprap, top of apron, bottom of riprap and bottom of filter elevations, the rock size and the filter.")

            left_top_initial = float(bridge_low_chord.at[0,"Bent CL Sta"])+2
            right_top_initial = float(bridge_low_chord['Bent CL Sta'].tail(1).values[0])-2
            top_elevation_initial = float(bridge_low_chord.at[0,"Low Chord Elev"])-3
            toe_elevation_initial = float(bridge_low_chord.at[0,"Low Chord Elev"])-15

            # channel-side face of each abutment wall: the riprap ends here, and by
            # default the slope starts here so the top of riprap is at the set elevation
            try:
                face_left_initial, face_right_initial = abutment_face_stations(
                    pier_data_dict, all_pile_elements["Bent ID"].dropna().tolist())
            except ValueError:
                face_left_initial, face_right_initial = left_top_initial, right_top_initial
            left_top_initial, right_top_initial = float(face_left_initial), float(face_right_initial)
            top_sta_left = st.number_input("Left Top of Slope Station (ft)", min_value=-10000.0, max_value=10000.0, value=left_top_initial, step=0.25,
                                           help="Defaults to the abutment wall face, so the riprap meets the wall at the top of slope elevation.")
            top_sta_right = st.number_input("Right Top of Slope Station (ft)", min_value=-10000.0, max_value=10000.0, value=right_top_initial, step=0.25,
                                            help="Defaults to the abutment wall face, so the riprap meets the wall at the top of slope elevation.")
            top_elevation_left = st.number_input("Left Top of Slope Elevation (ft)", min_value=0.0, max_value=10000.0, value=top_elevation_initial, step=0.25)
            top_elevation_right = st.number_input("Right Top of Slope Elevation (ft)", min_value=0.0, max_value=10000.0, value=top_elevation_initial, step=0.25)
            toe_elevation_left = st.number_input("Left Toe Elevation / Top of Apron (ft)", min_value=0.0, max_value=10000.0, value=toe_elevation_initial, step=0.25)
            toe_elevation_right = st.number_input("Right Toe Elevation / Top of Apron (ft)", min_value=0.0, max_value=10000.0, value=toe_elevation_initial, step=0.25)
            left_face_sta = st.number_input("Left Abutment Wall Face Station (riprap ends here) (ft)", min_value=-10000.0, max_value=10000.0,
                                            value=float(face_left_initial), step=0.25,
                                            help="Defaults to the channel-side face of the left abutment stem.")
            right_face_sta = st.number_input("Right Abutment Wall Face Station (riprap ends here) (ft)", min_value=-10000.0, max_value=10000.0,
                                             value=float(face_right_initial), step=0.25,
                                             help="Defaults to the channel-side face of the right abutment stem.")
            try:
                left_polygon_points, right_polygon_points, abutment_data_dict = draw_abutments(
                    top_sta_left, top_sta_right,
                    top_elevation_left, top_elevation_right,
                    toe_elevation_left, toe_elevation_right,
                    slope=slope_hv, rr_depth=rr_depth, apron_length=apron_length,
                    filter_thickness=filter_thickness, d50=d50_in / 12.0)
                if not riprap_is_flat:
                    st.write(f"Computed toe stations: left {abutment_data_dict['left']['toe'][0]:.2f} ft, "
                             f"right {abutment_data_dict['right']['toe'][0]:.2f} ft")
            except ValueError as err:
                st.error(f"Sloping abutment input error: {err}")
                draw_sloping_abutment = False
                left_polygon_points = right_polygon_points = abutment_data_dict = None
                left_face_sta = right_face_sta = None
    # ---- wingwalls ----
    draw_wingwalls_cb = st.checkbox("Draw Wingwalls?",
                                    help="Draws wingwalls in elevation beyond each abutment, extending from the back face of the abutment stem along the bank.")
    wingwalls = None
    if draw_wingwalls_cb:
        with st.expander("View Or Edit Wingwall Data"):
            try:
                ww_left_id, ww_right_id = find_abutment_ids(pier_data_dict, all_pile_elements["Bent ID"].dropna().tolist())
            except ValueError:
                ww_left_id = ww_right_id = None
            gl_sta = pd.to_numeric(ground_line['Offset Station'], errors='coerce')
            gl_el = pd.to_numeric(ground_line['Elev'], errors='coerce')

            def _ww_defaults(bid, d):
                pdat = pier_data_dict[bid]
                half = max(float(pdat['Pier Stem Top Width']), float(pdat['Pier Stem Bottom Width'])) / 2.0
                back = float(pdat['Bent CL Sta']) + d * half
                top0 = float(pdat['High Chord Elev'])
                bot = float(pdat['Bottom of Footing Elev']) + float(pdat['Footing Height']) + float(pdat['Footing Cap Height'])
                length = 15.0
                g_end = float(np.interp(back + d * length, gl_sta, gl_el))
                ft = float(pdat['Footing Height']) + float(pdat['Footing Cap Height'])
                return length, top0, max(g_end + 1.0, bot + 1.0), bot, ft

            wingwalls = {}
            for side_name, bid, d in (("Left", ww_left_id, -1), ("Right", ww_right_id, +1)):
                if bid is None:
                    continue
                st.markdown(f"**{side_name} Wingwall**")
                on = st.checkbox(f"Draw {side_name.lower()} wingwall", value=True, key=f"ww_on_{side_name}")
                if not on:
                    continue
                try:
                    l0, t0, t1, b0, ft0 = _ww_defaults(bid, d)
                except Exception:
                    l0, t0, t1, b0, ft0 = 15.0, 0.0, 0.0, 0.0, 1.5
                c1, c2 = st.columns(2)
                length = c1.number_input(f"{side_name} Wingwall Length (ft)", min_value=0.0, max_value=500.0, value=float(round(l0, 2)), step=0.5,
                                         help="Horizontal length from the back face of the abutment stem along the bank.", key=f"ww_len_{side_name}")
                bottom = c2.number_input(f"{side_name} Wingwall Bottom Elevation (ft)", min_value=0.0, max_value=10000.0, value=float(round(b0, 2)), step=0.25,
                                         help="Defaults to the top of the abutment footing.", key=f"ww_bot_{side_name}")
                top_start = c1.number_input(f"{side_name} Top Elevation at Abutment (ft)", min_value=0.0, max_value=10000.0, value=float(round(t0, 2)), step=0.25,
                                            help="Defaults to the top of deck.", key=f"ww_t0_{side_name}")
                top_end = c2.number_input(f"{side_name} Top Elevation at End (ft)", min_value=0.0, max_value=10000.0, value=float(round(t1, 2)), step=0.25,
                                          help="Defaults to 1 ft above the ground line at the end of the wingwall.", key=f"ww_t1_{side_name}")
                thickness = c1.number_input(f"{side_name} Wall Thickness (ft)", min_value=0.0, max_value=20.0, value=1.0, step=0.25,
                                            help="Shown as the band along the top of the wall and at the end of the wall.", key=f"ww_th_{side_name}")
                footing_thickness = c2.number_input(f"{side_name} Footing Thickness (ft, 0 = no footing)", min_value=0.0, max_value=20.0,
                                                    value=float(round(ft0, 2)), step=0.25,
                                                    help="Spread footing under the wingwall. Its top is the wingwall bottom elevation. Defaults to the abutment footing thickness.",
                                                    key=f"ww_ft_{side_name}")
                footing_toe = c1.number_input(f"{side_name} Footing Projection Past Wall End (ft)", min_value=0.0, max_value=50.0, value=2.0, step=0.25,
                                              help="How far the footing extends beyond the end of the wall.", key=f"ww_toe_{side_name}")
                wingwalls[side_name.lower()] = dict(length=length, top_start=top_start, top_end=top_end,
                                                    bottom=bottom, thickness=thickness,
                                                    footing_thickness=footing_thickness, footing_toe=footing_toe)
    include_abutment_riprap = st.checkbox("Include Abutment Riprap?", disabled=not draw_sloping_abutment,
                                          help="Fills the sloping abutment riprap layer and apron with the riprap image.")
    if include_abutment_riprap:
        with st.expander("View Or Edit Abutment Rip Rap Data"):
            riprap_rock_scale = st.number_input("Riprap rock size scale", min_value=0.1, max_value=5.0, value=1.0, step=0.1,
                                                help="1.0 sizes the rocks so the median rock (D50) is half the riprap thickness. Increase for larger rocks.")
            

       
       
        

    

    st.header("Scour Figures by Recurrence Interval")
    st.write("The figures below show the scour data for each recurrence interval. You can download each figure by clicking the download button below each plot.")
    profile_events = []          # (event, main_dict, wse_station, wse_elev) for the profile
    for year in events[0]:
        if i == 0:
            recur = 0
            wse_station = wse_data['WSE 100yr Station']
            wse_elev = wse_data['WSE 100yr']
        else:
            recur = 1
            wse_station = wse_data['WSE 500yr Station']
            wse_elev = wse_data['WSE 500yr']
        event = events[0][i]
       
        main_dict = generate_figure(pier_data_dict, 
                        ground_line,
                        scour_data_df, 
                        lateral_stability,
                        wse_station, 
                        wse_elev, 
                        event,
                        recur,
                        contraction_data,
                        all_pile_elements,
                        pier_scourCone_shift,
                        line_smoothing_coeff,
                        left_tieIn_shift,
                        right_tieIn_shift,
                        left_abut_shift,
                        right_abut_shift,
                        scourCone_elev_shift,
                        left_abut_match,
                        right_abut_match,
                        cs_condition_mc,
                        smooth_gl,
                        )
       
        figure = create_Mainfigure(main_dict, 
                                   event,
                                   all_pile_elements,
                                   pier_data_dict,
                                   pile_data,
                                   wse_station, 
                                   wse_elev,
                                   ground_line,
                                   bridge_low_chord,
                                   bridge_high_chord,
                                   contraction_data,
                                   fig_width,
                                   fig_height,
                                   left_polygon_points if draw_sloping_abutment else None, 
                                   right_polygon_points if draw_sloping_abutment else None, 
                                   include_abutment_riprap and draw_sloping_abutment,
                                   riprap_rock_scale if include_abutment_riprap else 1.0,
                                   None,
                                   abutment_data_dict if draw_sloping_abutment else None,
                                   left_face_sta if draw_sloping_abutment else None,
                                   right_face_sta if draw_sloping_abutment else None,
                                   show_riprap_callouts if draw_sloping_abutment else False,
                                   filter_label if draw_sloping_abutment else "Filter",
                                   h_scale=h_scale,
                                   v_scale=v_scale,
                                   fillet_in=fillet_in,
                                   close_footings=close_footings,
                                   draw_railing=draw_railing,
                                   railing_height=railing_height,
                                   railing_post_spacing=railing_post_spacing,
                                   railing_rails=int(railing_rails),
                                   show_riprap_dimensions=show_riprap_dimensions if draw_sloping_abutment else False,
                                   wingwalls=wingwalls,
                                   font_scale=font_scale / 100.0,
                                   )
        st.pyplot(figure)
        
        
        #allow user to download the figure
        buf = io.BytesIO()
        figure.savefig(buf, format="png")
        buf.seek(0)
        figure = buf.getvalue()
        st.download_button(label=f"Download {events[0][i]} Figure", data=figure, file_name=f"scour_plot_{events[0][i]}.png")
        profile_events.append((event, main_dict, wse_station, wse_elev))
        i+=1

    # ---------------------------------------------------------------------
    # Longitudinal profile (along the flow, through the structure)
    # ---------------------------------------------------------------------
    st.divider()
    st.header("Longitudinal Profile")
    if PROFILE_MISSING_INPUTS:
        st.error(
            "The deployed src/utils/plotting_utils/profile_utils.py is older than this page "
            f"(it does not accept: {', '.join(PROFILE_MISSING_INPUTS)}). Commit and push the "
            "latest profile_utils.py together with pages/01_generate_scour_plots.py, then use "
            "Manage app > Reboot app on Streamlit Cloud."
        )
    draw_profile = st.checkbox(
        "Generate Longitudinal Profile?",
        help="Draws a profile along the flow (upstream to downstream) through the structure: the deck, the existing "
             "footing seen beyond, optional new spread footings, the riprap with key-in toes, the ground line, scour "
             "elevations, match lines at the structure faces, length/slope braces and elevation call-outs. "
             "Station 0+00 is the upstream face of the structure.")
    if draw_profile:
        def _num(series):
            return pd.to_numeric(series, errors='coerce').to_numpy(dtype=float)

        def _interp_at(x, xs, ys):
            xs, ys = np.asarray(xs, dtype=float), np.asarray(ys, dtype=float)
            ok = np.isfinite(xs) & np.isfinite(ys)
            if ok.sum() < 2:
                return np.nan
            o = np.argsort(xs[ok])
            return float(np.interp(x, xs[ok][o], ys[ok][o]))

        gl_sta_p, gl_el_p = _num(ground_line['Offset Station']), _num(ground_line['Elev'])
        okg = np.isfinite(gl_sta_p) & np.isfinite(gl_el_p)
        gl_sta_p, gl_el_p = gl_sta_p[okg], gl_el_p[okg]
        bent_ids_p = all_pile_elements["Bent ID"].dropna().tolist()
        try:
            face_a, face_b = abutment_face_stations(pier_data_dict, bent_ids_p)
        except Exception:
            face_a, face_b = float(np.nanmin(gl_sta_p)), float(np.nanmax(gl_sta_p))
        in_open = (gl_sta_p >= min(face_a, face_b)) & (gl_sta_p <= max(face_a, face_b))
        if in_open.any():
            thalweg_sta = float(gl_sta_p[in_open][np.argmin(gl_el_p[in_open])])
        else:
            thalweg_sta = float(gl_sta_p[np.argmin(gl_el_p)]) if len(gl_sta_p) else 0.0

        with st.expander("Profile Location and Structure", expanded=True):
            c1, c2 = st.columns(2)
            prof_sta = c1.number_input("Cross-Section Station of the Profile (ft)", value=float(round(thalweg_sta, 2)), step=1.0,
                                       help="Where the profile cuts the cross section. Defaults to the lowest ground point between "
                                            "the abutments. Used for the default ground, deck, riprap and scour elevations.", key="pf_sta")
            prof_len = c2.number_input("Structure Length Along the Flow (ft)", min_value=1.0, max_value=2000.0, value=40.0, step=0.25,
                                       help="Upstream face (Match Line A, station 0+00) to downstream face (Match Line B), "
                                            "e.g. the out-to-out deck width.", key="pf_len")
            g0 = _interp_at(prof_sta, gl_sta_p, gl_el_p)
            g0 = 0.0 if not np.isfinite(g0) else g0
            low0 = _interp_at(prof_sta, bridge_low_chord['Bent CL Sta'], bridge_low_chord['Low Chord Elev'])
            high0 = _interp_at(prof_sta, bridge_high_chord['Bent CL Sta'], bridge_high_chord['High Chord Elev'])
            low0 = g0 + 8.0 if not np.isfinite(low0) else low0
            high0 = low0 + 3.0 if not np.isfinite(high0) else high0
            pf_deck_on = st.checkbox("Draw deck", value=True, key="pf_deck_on")
            c1, c2 = st.columns(2)
            pf_deck_top = c1.number_input("Deck Top Elevation (ft)", value=float(round(high0, 2)), step=0.25,
                                          help="Defaults to the high chord at the profile station.", key="pf_dt")
            pf_deck_bot = c2.number_input("Deck Bottom Elevation (ft)", value=float(round(low0, 2)), step=0.25,
                                          help="Defaults to the low chord at the profile station.", key="pf_db")
            pf_deck_us = c1.number_input("Deck Extension Upstream of Face (ft)", min_value=0.0, max_value=500.0, value=0.0, step=0.5, key="pf_dus")
            pf_deck_ds = c2.number_input("Deck Extension Downstream of Face (ft)", min_value=0.0, max_value=500.0, value=0.0, step=0.5, key="pf_dds")

        with st.expander("Profile Riprap"):
            pf_rr_on = st.checkbox("Draw riprap", value=True, key="pf_rr_on")
            c1, c2 = st.columns(2)
            pf_rr_top_us = c1.number_input("Top of Riprap at Upstream Face (ft)", value=float(round(g0, 2)), step=0.25,
                                           help="Defaults to the ground at the profile station.", key="pf_rtu")
            pf_rr_top_ds = c2.number_input("Top of Riprap at Downstream Face (ft)", value=float(round(g0, 2)), step=0.25, key="pf_rtd")
            pf_rr_depth = c1.number_input("Riprap Depth / Thickness (ft)", min_value=0.25, max_value=50.0, value=2.0, step=0.25, key="pf_rd")
            pf_rr_label = c2.text_input("Riprap Description", value="Riprap", help="e.g. Class III Riprap", key="pf_rl")
            pf_us_slope = c1.text_input("Upstream Slope (H:V)", value="2:1",
                                        help="The riprap top slopes down at this H:V from the upstream face to the key-in. "
                                             "Enter 0 for a flat extension of the same thickness.", key="pf_us")
            pf_ds_slope = c2.text_input("Downstream Slope (H:V)", value="2:1", key="pf_ds")
            pf_us_key = c1.number_input("Upstream Key-In Bottom Elevation (ft)", value=float(round(g0 - 4.0, 2)), step=0.25,
                                        help="Elevation of the flat bottom of the upstream key-in. The sloped length (L1) is "
                                             "calculated from the drop from the top of riprap at the face and the slope.",
                                        key="pf_uk")
            pf_ds_key = c2.number_input("Downstream Key-In Bottom Elevation (ft)", value=float(round(g0 - 4.0, 2)), step=0.25,
                                        help="Elevation of the flat bottom of the downstream key-in. The sloped length is "
                                             "calculated from the drop from the top of riprap at the face and the slope.",
                                        key="pf_dk")
            pf_us_len = c1.number_input("Upstream Flat Length Beyond Face (ft)", min_value=0.0, max_value=1000.0, value=8.0, step=0.5,
                                        help="Used only when the upstream slope is 0 (flat). 0 = riprap stops at the face.",
                                        key="pf_ul")
            pf_ds_len = c2.number_input("Downstream Flat Length Beyond Face (ft)", min_value=0.0, max_value=1000.0, value=8.0, step=0.5,
                                        help="Used only when the downstream slope is 0 (flat). 0 = riprap stops at the face.",
                                        key="pf_dl")
            pf_us_none = c1.checkbox("No upstream riprap beyond face", value=False, key="pf_un")
            pf_ds_none = c2.checkbox("No downstream riprap beyond face", value=False, key="pf_dn")
            pf_filter_t = c1.number_input("Filter Thickness (ft)", min_value=0.0, max_value=10.0, value=0.5, step=0.25,
                                          help="Filter layer under the riprap, following the bottom of riprap and the "
                                               "key-ins (same as the cross-section abutments). Use 0 to hide it.",
                                          key="pf_ft")
            pf_filter_lbl = c2.text_input("Filter Description", value="Filter",
                                          help="Text used in the filter call-out, e.g. Geotextile Filter or Granular Filter",
                                          key="pf_fl")
            pf_texture = c1.checkbox("Fill with riprap texture", value=True, key="pf_tex")
            pf_rock_scale = c2.number_input("Riprap rock size scale", min_value=0.1, max_value=5.0, value=1.0, step=0.1, key="pf_rs")
            for nm, sl, top_f, kel in (("Upstream", pf_us_slope, pf_rr_top_us, pf_us_key),
                                       ("Downstream", pf_ds_slope, pf_rr_top_ds, pf_ds_key)):
                try:
                    h_, v_ = parse_slope(sl)
                except ValueError as err:
                    st.error(f"{nm} slope: {err}")
                    pf_rr_on = False
                    continue
                if h_ != 0 and not ((nm == "Upstream" and pf_us_none) or (nm == "Downstream" and pf_ds_none)):
                    if kel >= top_f:
                        st.error(f"{nm} key-in bottom elevation ({kel:.2f}) must be below the top of riprap "
                                 f"at the {nm.lower()} face ({top_f:.2f}).")
                        pf_rr_on = False
                    else:
                        st.caption(f"{nm} sloped length = ({top_f:.2f} - {kel:.2f}) x {h_:g}/{v_:g} = "
                                   f"{(top_f - kel) * h_ / v_:.2f} ft")

        with st.expander("Profile Footings"):
            try:
                ab_id = find_abutment_ids(pier_data_dict, bent_ids_p)[0]
                ab = pier_data_dict[ab_id]
                fe0 = float(ab['Bottom of Footing Elev'])
                ce0 = fe0 + float(ab['Footing Height']) + float(ab['Footing Cap Height'])
            except Exception:
                fe0, ce0 = g0 - 3.0, g0
            pf_ft_on = st.checkbox("Draw existing spread footing (seen beyond)", value=True,
                                   help="The abutment footing beyond the profile, drawn lighter, between the structure faces.", key="pf_ft_on")
            c1, c2 = st.columns(2)
            pf_ft_label = c1.text_input("Existing Footing Label", value="Existing Spread Footing", key="pf_ftl")
            pf_ft_fe = c1.number_input("Existing Footing Bottom Elevation (ft)", value=float(round(fe0, 2)), step=0.25,
                                       help="Defaults to the abutment bottom of footing.", key="pf_ftfe")
            pf_ft_ce = c2.number_input("Existing Footing Top Elevation (ft)", value=float(round(ce0, 2)), step=0.25,
                                       help="Defaults to the abutment top of footing.", key="pf_ftce")
            pf_end = {}
            for key, nm in (("us", "Upstream"), ("ds", "Downstream")):
                st.markdown(f"**New Spread Footing - {nm}**")
                on = st.checkbox(f"Draw {nm.lower()} new spread footing", value=False, key=f"pf_ef_on_{key}")
                if not on:
                    continue
                c1, c2 = st.columns(2)
                ce_def = float(round((pf_rr_top_us if key == "us" else pf_rr_top_ds) - pf_rr_depth, 2))
                e_len = c1.number_input(f"{nm} Footing Length Beyond Face (ft)", min_value=0.0, max_value=1000.0, value=10.0, step=0.5, key=f"pf_ef_l_{key}")
                e_lbl = c2.text_input(f"{nm} Footing Label", value="New Spread Footing", key=f"pf_ef_t_{key}")
                e_fe = c1.number_input(f"{nm} Footing Bottom Elevation (ft)", value=float(round(ce_def - 3.0, 2)), step=0.25, key=f"pf_ef_fe_{key}")
                e_ce = c2.number_input(f"{nm} Footing Top Elevation (ft)", value=ce_def, step=0.25, key=f"pf_ef_ce_{key}")
                pf_end[key] = dict(length=e_len, bottom=e_fe, top=e_ce, label=e_lbl)

        with st.expander("Profile Ground Line"):
            st.caption("Existing ground along the profile. Profile station 0 is the upstream face; add rows for breaks in grade.")
            gl_default = pd.DataFrame({"Profile Station (ft)": [-40.0, float(prof_len) + 40.0],
                                       "Elevation (ft)": [round(g0, 2), round(g0, 2)]})
            pf_ground = st.data_editor(gl_default, num_rows="dynamic", key="pf_ground")

        with st.expander("Profile Scour Elevations and Water Surface"):
            st.caption("Elevations drawn across the whole profile for each event. Defaults are the cross-section values at the "
                       "profile station. Clear a cell to leave that line off.")
            ltd_on = False
            try:
                ltd_on = float(contraction_data['LTD Depth'].values[0]) != 0
            except Exception:
                ltd_on = False
            rows = []
            for ev, md, w_sta, w_el in profile_events:
                def _at(key):
                    try:
                        arr = md[ev][key][0]
                        return round(_interp_at(prof_sta, arr[0], arr[1]), 2)
                    except Exception:
                        return np.nan
                rows.append({"Event": str(ev),
                             "Contraction Scour Elev": _at("contraction_scour"),
                             "Total Scour Elev": _at("total_scour"),
                             "LTD Elev": _at("ltd") if ltd_on else np.nan,
                             "WSE": round(_interp_at(prof_sta, w_sta, w_el), 2) if len(w_sta) else np.nan})
            pf_scour = st.data_editor(pd.DataFrame(rows), disabled=["Event"], key="pf_scour")
            pf_show_wse = st.checkbox("Show water surface", value=False, key="pf_wse")

        with st.expander("Profile Along Abutment Walls (Riprap Sloping Up to the Walls)"):
            st.caption("For riprap placed on a side slope up against the abutment walls (so placement does not "
                       "undermine the footings) that slopes down at a set H:V to meet the centerline riprap. "
                       "Draws a separate figure: the 3D riprap projected onto the profile plane, with the side "
                       "slope from the wall in front and the centerline riprap behind it shown faded and dashed. "
                       "The centerline riprap, filter, deck, footings, scour and labels come from the inputs above.")
            pf_wall_on = st.checkbox("Generate profile along abutment walls (separate figure)", value=False,
                                     key="pf_wall_on", disabled=not pf_rr_on)
            if pf_wall_on:
                c1, c2 = st.columns(2)
                _xs_slope = slope_hv if draw_sloping_abutment else "2:1"
                pf_wall_side = c1.text_input("Side Slope From Wall to Centerline Riprap (H:V)", value=_xs_slope,
                                             help="Transverse slope of the riprap from the top at the wall down to the "
                                                  "centerline riprap (as on the cross section).", key="pf_w_side")
                pf_wall_title = c2.text_input("Wall Profile Title", value="Profile Along Abutment Walls", key="pf_w_title")
                pf_wall_top_us = c1.number_input("Top of Riprap at Wall, Upstream Face (ft)",
                                                 value=float(round(pf_rr_top_us + 3.0, 2)), step=0.25, key="pf_w_tu")
                pf_wall_top_ds = c2.number_input("Top of Riprap at Wall, Downstream Face (ft)",
                                                 value=float(round(pf_rr_top_ds + 3.0, 2)), step=0.25, key="pf_w_td")
                pf_wall_us_slope = c1.text_input("Wall Upstream End Slope (H:V)", value=pf_us_slope,
                                                 help="Slope of the wall riprap down to its upstream key-in. 0 = flat.",
                                                 key="pf_w_us")
                pf_wall_ds_slope = c2.text_input("Wall Downstream End Slope (H:V)", value=pf_ds_slope, key="pf_w_ds")
                pf_wall_us_key = c1.number_input("Wall Upstream Key-In Bottom Elevation (ft)", value=float(pf_us_key),
                                                 step=0.25, key="pf_w_uk")
                pf_wall_ds_key = c2.number_input("Wall Downstream Key-In Bottom Elevation (ft)", value=float(pf_ds_key),
                                                 step=0.25, key="pf_w_dk")
                pf_wall_note = st.text_input("Centerline Riprap Note", key="pf_w_note",
                                             value="Centerline riprap shown dashed - see centerline profile",
                                             help="Call-out pointing at the dashed centerline riprap. Leave blank to hide.")
                pf_wall_own_ground = st.checkbox("Use a separate ground line along the walls", value=False, key="pf_w_g_on")
                pf_wall_ground = st.data_editor(pf_ground, num_rows="dynamic", key="pf_w_ground") \
                    if pf_wall_own_ground else pf_ground
                for nm, sl in (("Side", pf_wall_side), ("Wall upstream", pf_wall_us_slope),
                               ("Wall downstream", pf_wall_ds_slope)):
                    try:
                        parse_slope(sl)
                    except ValueError as err:
                        st.error(f"{nm} slope: {err}")
                        pf_wall_on = False
                for nm, wt, ct in (("upstream", pf_wall_top_us, pf_rr_top_us), ("downstream", pf_wall_top_ds, pf_rr_top_ds)):
                    if wt < ct:
                        st.error(f"Top of riprap at the wall ({wt:.2f}) must not be below the centerline riprap "
                                 f"({ct:.2f}) at the {nm} face.")
                        pf_wall_on = False
                if pf_wall_on:
                    try:
                        _h, _v = parse_slope(pf_wall_side)
                        st.caption(f"Side slope horizontal width: upstream {(pf_wall_top_us - pf_rr_top_us) * _h / _v:.2f} ft, "
                                   f"downstream {(pf_wall_top_ds - pf_rr_top_ds) * _h / _v:.2f} ft")
                    except ValueError:
                        pass

        with st.expander("Profile Labels and Scale"):
            c1, c2 = st.columns(2)
            pf_title = c1.text_input("Profile Title", value="Longitudinal Profile Along Centerline", key="pf_title")
            pf_title_event = c2.checkbox("Add event name to title", value=True, key="pf_title_ev")
            pf_ml_a_on = c1.checkbox("Show upstream match line", value=True, key="pf_mla_on")
            pf_ml_b_on = c2.checkbox("Show downstream match line", value=True, key="pf_mlb_on")
            pf_ml_a = c1.text_input("Upstream Match Line Label", value="Match Line A", help="Leave blank to hide.",
                                    key="pf_mla", disabled=not pf_ml_a_on)
            pf_ml_b = c2.text_input("Downstream Match Line Label", value="Match Line B", help="Leave blank to hide.",
                                    key="pf_mlb", disabled=not pf_ml_b_on)
            pf_ml_a_off = c1.number_input("Upstream Match Line Offset from Upstream Face (ft)", min_value=-2000.0,
                                          max_value=2000.0, value=0.0, step=0.5, key="pf_mla_off", disabled=not pf_ml_a_on,
                                          help="0 = at the upstream face (station 0+00). Negative moves it upstream, "
                                               "positive moves it downstream.")
            pf_ml_b_off = c2.number_input("Downstream Match Line Offset from Downstream Face (ft)", min_value=-2000.0,
                                          max_value=2000.0, value=0.0, step=0.5, key="pf_mlb_off", disabled=not pf_ml_b_on,
                                          help="0 = at the downstream face (end of the structure length). Negative moves "
                                               "it upstream, positive moves it downstream.")
            st.caption(f"Match line stations: upstream {0.0 + pf_ml_a_off:.2f} ft, "
                       f"downstream {prof_len + pf_ml_b_off:.2f} ft (0+00 at the upstream face).")
            pf_braces = c1.checkbox("Show length / slope braces (L1, L2, L3)", value=True, key="pf_br")
            pf_callouts = c2.checkbox("Show elevation call-outs", value=True, key="pf_co")
            pf_flow = c1.checkbox("Show flow arrow", value=True, key="pf_flow")
            pf_h_scale = c1.selectbox("Profile Horizontal Scale (1 in = ft)",
                                      ["Auto", 1, 2, 3, 4, 5, 6, 10, 20, 30, 40, 50, 60, 100, 200, 300, 400, 500, 600, 1000],
                                      index=0, key="pf_hs")
            pf_v_scale = c2.selectbox("Profile Vertical Scale (1 in = ft)",
                                      ["Auto", 0.5, 1, 2, 3, 4, 5, 6, 10, 20, 30, 40, 50, 60, 100],
                                      index=0, key="pf_vs")

        g_tab = pf_ground.apply(pd.to_numeric, errors='coerce').dropna()
        ground_pts = list(zip(g_tab.iloc[:, 0], g_tab.iloc[:, 1])) if len(g_tab.columns) >= 2 else []

        def _cell(row, col):
            v = pd.to_numeric(pd.Series([row.get(col)]), errors='coerce').iloc[0]
            return float(v) if np.isfinite(v) else None

        pf_cl_riprap = dict(top_us=pf_rr_top_us, top_ds=pf_rr_top_ds, depth=pf_rr_depth,
                            us_slope=pf_us_slope, us_key_el=None if pf_us_none else pf_us_key,
                            us_length=0.0 if pf_us_none else pf_us_len,
                            ds_slope=pf_ds_slope, ds_key_el=None if pf_ds_none else pf_ds_key,
                            ds_length=0.0 if pf_ds_none else pf_ds_len,
                            filter_thickness=pf_filter_t, filter_label=pf_filter_lbl,
                            label=pf_rr_label) if pf_rr_on else None
        pf_wall_figs = bool(pf_rr_on and pf_wall_on)
        if pf_wall_figs:
            pf_wall_riprap = dict(pf_cl_riprap, top_us=pf_wall_top_us, top_ds=pf_wall_top_ds,
                                  us_slope=pf_wall_us_slope, ds_slope=pf_wall_ds_slope,
                                  us_key_el=None if pf_us_none else pf_wall_us_key,
                                  ds_key_el=None if pf_ds_none else pf_wall_ds_key)
            wg_tab = pf_wall_ground.apply(pd.to_numeric, errors='coerce').dropna()
            wall_ground_pts = list(zip(wg_tab.iloc[:, 0], wg_tab.iloc[:, 1])) if len(wg_tab.columns) >= 2 else []

        for k, (ev, md, w_sta, w_el) in enumerate(profile_events):
            row = pf_scour.iloc[k].to_dict() if k < len(pf_scour) else {}
            try:
                prof_fig = create_profile_figure(
                    prof_len,
                    riprap=pf_cl_riprap,
                    deck=dict(top=pf_deck_top, bottom=pf_deck_bot, us_ext=pf_deck_us, ds_ext=pf_deck_ds) if pf_deck_on else None,
                    footing=dict(bottom=pf_ft_fe, top=pf_ft_ce, label=pf_ft_label) if pf_ft_on else None,
                    end_footings=pf_end,
                    ground=ground_pts,
                    scour=dict(contraction=_cell(row, "Contraction Scour Elev"),
                               total=_cell(row, "Total Scour Elev"),
                               ltd=_cell(row, "LTD Elev")),
                    wse=_cell(row, "WSE") if pf_show_wse else None,
                    title=f"{pf_title} - {ev}" if pf_title_event else pf_title,
                    match_labels=(pf_ml_a if pf_ml_a_on else "", pf_ml_b if pf_ml_b_on else ""),
                    match_stations=(0.0 + pf_ml_a_off, prof_len + pf_ml_b_off),
                    show_braces=pf_braces,
                    show_callouts=pf_callouts,
                    include_riprap_texture=pf_texture,
                    riprap_rock_scale=pf_rock_scale,
                    fig_width=fig_width, fig_height=fig_height,
                    h_scale=pf_h_scale, v_scale=pf_v_scale,
                    flow_arrow=pf_flow,
                    font_scale=font_scale / 100.0,
                )
            except Exception as err:
                st.error(f"Could not draw the longitudinal profile for {ev}: {err}")
                continue
            st.pyplot(prof_fig)
            buf = io.BytesIO()
            prof_fig.savefig(buf, format="png")
            buf.seek(0)
            st.download_button(label=f"Download {ev} Longitudinal Profile", data=buf.getvalue(),
                               file_name=f"longitudinal_profile_{ev}.png", key=f"pf_dl_{k}")
            if not pf_wall_figs:
                continue
            try:
                wall_fig = create_profile_figure(
                    prof_len,
                    riprap=pf_wall_riprap,
                    centerline_riprap=pf_cl_riprap,
                    side_slope=pf_wall_side,
                    centerline_note=pf_wall_note,
                    deck=dict(top=pf_deck_top, bottom=pf_deck_bot, us_ext=pf_deck_us, ds_ext=pf_deck_ds) if pf_deck_on else None,
                    footing=dict(bottom=pf_ft_fe, top=pf_ft_ce, label=pf_ft_label) if pf_ft_on else None,
                    end_footings=pf_end,
                    ground=wall_ground_pts,
                    scour=dict(contraction=_cell(row, "Contraction Scour Elev"),
                               total=_cell(row, "Total Scour Elev"),
                               ltd=_cell(row, "LTD Elev")),
                    wse=_cell(row, "WSE") if pf_show_wse else None,
                    title=f"{pf_wall_title} - {ev}" if pf_title_event else pf_wall_title,
                    match_labels=(pf_ml_a if pf_ml_a_on else "", pf_ml_b if pf_ml_b_on else ""),
                    match_stations=(0.0 + pf_ml_a_off, prof_len + pf_ml_b_off),
                    show_braces=pf_braces,
                    show_callouts=pf_callouts,
                    include_riprap_texture=pf_texture,
                    riprap_rock_scale=pf_rock_scale,
                    fig_width=fig_width, fig_height=fig_height,
                    h_scale=pf_h_scale, v_scale=pf_v_scale,
                    flow_arrow=pf_flow,
                    font_scale=font_scale / 100.0,
                )
            except Exception as err:
                st.error(f"Could not draw the profile along the abutment walls for {ev}: {err}")
                continue
            st.pyplot(wall_fig)
            buf = io.BytesIO()
            wall_fig.savefig(buf, format="png")
            buf.seek(0)
            st.download_button(label=f"Download {ev} Profile Along Abutment Walls", data=buf.getvalue(),
                               file_name=f"wall_profile_{ev}.png", key=f"pf_wdl_{k}")
     
    st.divider()
    