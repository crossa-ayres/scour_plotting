import pandas as pd 
import matplotlib
matplotlib.use('agg')
import matplotlib.pyplot as plt
import matplotlib.ticker as plticker
from matplotlib.patches import Polygon
from copy import deepcopy
from matplotlib.collections import PatchCollection, PolyCollection
from shapely.geometry import Point
from shapely.geometry import Polygon as shPoly
from matplotlib.path import Path
from matplotlib.patches import PathPatch
from matplotlib.transforms import Bbox
from shapelysmooth import taubin_smooth
from scipy.spatial import Voronoi
import numpy as np
import streamlit as st
pd.options.mode.copy_on_write = True


def recurrence_txt():
    """
    Returns a list of flags used to identify the columns in the DataFrame.
    """
    flags_100yr = ['CS + LTD Depth (100-yr)', 'Local Scour Depth (100-yr)', 'Scour Datum Elev.', 'WSE 100yr','abut scour 100','100-Year Scour Design', 'Scour Elevation 100yr']
    flags_500yr = ['CS + LTD Depth (500-yr)', 'Local Scour Depth (500-yr)', 'Scour Datum Elev.', 'WSE 500yr','abut scour 500','500-Year Scour Check', 'Scour Elevation 500yr']
    return [flags_100yr, flags_500yr]

def generate_pier_scour_df(bridge_data):
    """
    Generates a dictionary of pier data and other related data from the bridge data DataFrame.
    Args:
        bridge_data (DataFrame): DataFrame containing bridge data.
    Returns:
        list: A list containing the pier data dictionary, 
            individual pier IDs, 
            low chord data, 
            high chord data, 
            ground line data, 
            scour data DataFrame, 
            bank stations, 
            lateral stability, 
            long term degradation, 
            abutment scour elevation, 
            abutment station data, 
            and water surface elevation data.
    """
    
    pier_data_dict = {}
    events = bridge_data[['scour design interval',
                          'scour check title'	
                          ]]
    events = events.dropna()
    try:
        piles = bridge_data[["pile_sta_right_h",
                             "pile_elev_right_h",
                             "pile_sta_right_l",
                             "pile_elev_right_l",
                             "pile_sta_left_h",	
                             "pile_elev_left_h",
                             "pile_sta_left_l",	
                             "pile_elev_left_l"]]
    except:
        pass
    scour_data_df = bridge_data[['Bent ID',
                                 'Scour Elevation 100yr',
                                 'Scour Elevation 500yr',
                                 "Scour Depth 100yr",
                                 "Scour Depth 500yr"]]
    
    scour_data_df = scour_data_df[2:]
    wse = bridge_data[['WSE 100yr Station',
                       'WSE 100yr',
                       'WSE 500yr Station',
                       'WSE 500yr']]
    
    contraction_data = bridge_data[['Thawleg Elevation',
                       'LTD Depth',
                       'CS + LTD Depth (100-yr)',
                       'CS + LTD Depth (500-yr)',
                       'CS Live Bed Main Channel - Depth',
                       'CS Clear Water Main Channel - Depth']]
    
    
    
    pier_data_df = bridge_data[['Bent ID',
                                'Bent CL Sta',
                                'Scour Elevation 100yr',
                                'Scour Elevation 500yr',
                                "cse",
                                'Bridge Thickness', 
                                'Pier Stem Top Width', 
                                'Pier Stem Bottom Width',
                                'Footing Cap Width',
                                'Footing Width',
                                'Footing Cap Height',
                                'Footing Height',
                                'Bottom of Footing Elev',
                                'Low Chord Elev',
                                'High Chord Elev',
                                "Abutment Scour Datum"
                                ]]
    
    pier_data_df['Bent ID'] = pier_data_df['Bent ID'].drop_duplicates()
    target_row = pier_data_df.iloc[1]
    pier_data_df = pd.concat([pier_data_df.drop(pier_data_df.index[1]), pd.DataFrame([target_row])]).reset_index(drop=True)
    all_pile_elements = bridge_data[['Bent ID']]
    
    bridge_low_chord = bridge_data[['Bent CL Sta','Low Chord Elev']]
    target_row = bridge_low_chord.iloc[1]
    bridge_low_chord= pd.concat([bridge_low_chord.drop(bridge_low_chord.index[1]), pd.DataFrame([target_row])]).reset_index(drop=True)
    bridge_low_chord = bridge_low_chord.dropna()
    bridge_high_chord = bridge_data[['Bent CL Sta','High Chord Elev']]
    target_row = bridge_high_chord.iloc[1]
    bridge_high_chord= pd.concat([bridge_high_chord.drop(bridge_high_chord.index[1]), pd.DataFrame([target_row])]).reset_index(drop=True)
    
    bridge_high_chord = bridge_high_chord.dropna()
    
    ground_line = bridge_data[['Offset Station', 'Elev']]
    ground_line = ground_line.dropna()
  
    
    

    for index, row in pier_data_df.iterrows():
        pier_data_dict[row['Bent ID']] = row
       
    
    return [pier_data_dict, 
            bridge_low_chord, 
            bridge_high_chord, 
            ground_line, 
            scour_data_df,  
            wse,
            events,
            contraction_data,
            piles,
            all_pile_elements]

def load_image(path):
    try:
        img = plt.imread(path)
        if img is None:
            raise ValueError("Image file could not be read.")
        return img
    except Exception as e:
        raise RuntimeError(f"Failed to load image: {e}")

# Polygon fill using image texture
def fill_polygon_with_image(ax, vertices, image):
    """
    ax: matplotlib Axes
    vertices: list of (x, y) polygon vertices
    image: numpy array loaded via plt.imread
    """

    # Validate vertices
    if not isinstance(vertices, (list, tuple)) or len(vertices) < 3:
        raise ValueError("Polygon must have at least 3 vertices.")
    for v in vertices:
        if not (isinstance(v, (list, tuple)) and len(v) == 2):
            raise ValueError("Each vertex must be a 2‑element list/tuple.")

    # Create polygon path
    verts = vertices + [vertices[0]]
    codes = [Path.MOVETO] + [Path.LINETO] * (len(vertices) - 1) + [Path.CLOSEPOLY]
    path = Path(verts, codes)

    # Add patch (invisible—only used for clipping)
    patch = PathPatch(path, facecolor='none')
    ax.add_patch(patch)

    # Fit image to polygon bounding box
    xs, ys = zip(*vertices)
    bbox = Bbox.from_extents(min(xs), min(ys), max(xs), max(ys))

    # Show image and clip to polygon
    ax.imshow(
        image,
        extent=[bbox.x0, bbox.x1, bbox.y0, bbox.y1],
        clip_path=patch,
        clip_on=True
    )


def generate_noise_texture(size=512, roughness=4):
    """
    Generates rock-like noise by combining multiple layers of blurred noise.
    size: output image size (size x size)
    roughness: number of noise layers (more = more detail)
    """
    base = np.zeros((size, size))
    for i in range(1, roughness + 1):
        # Generate noise
        noise = np.random.rand(size, size)
        # Blur by downsampling then upsampling
        factor = 2 ** i
        small = noise[::factor, ::factor]
        # Resize back by simple repeat (cheap blur)
        blurred = np.repeat(np.repeat(small, factor, axis=0), factor, axis=1)
        blurred = blurred[:size, :size]
        base += blurred

    # Normalize texture
    base = (base - base.min()) / (base.max() - base.min())
    return base

def point_in_poly(x, y, poly: Polygon):
    """
    Uses Matplotlib's built-in contains_point.
    """
    return poly.get_path().contains_point((x, y))
def random_rock_polygon(boundary_poly: Polygon, center, radius=0.3, irregularity=0.6, num_vertices=6):
    """
    Generate a random polygon around a center point.
    Ensures vertices stay inside the boundary polygon.
    """
    angles = np.linspace(0, 2*np.pi, num_vertices, endpoint=False)
    angles += np.random.rand(num_vertices) * irregularity

    verts = []
    for a in angles:
        r = radius * (0.6 + 0.8 * np.random.rand())
        x = center[0] + r * np.cos(a)
        y = center[1] + r * np.sin(a)

        # Pull vertex inward if it falls outside the boundary polygon
        if not point_in_poly(x, y, boundary_poly):
            x = (x + center[0]) / 2
            y = (y + center[1]) / 2

        verts.append([x, y])

    return np.array(verts)
def voronoi_fill_polygon(centers,minx, miny, maxx, maxy,left_geometry, num_points=100, point_radius=0.05):
    # Generate random points
    np.random.seed(40)
    padding = 5
    points = centers

    # Create Voronoi diagram
    vor = Voronoi(points, qhull_options='Qbb Qc Qx')
    #create a list of patches for the voronoi cells
   
    patches = []

    for region in vor.regions:
        if not -1 in region and len(region) > 0:
            polygon = [vor.vertices[i] for i in region]
            if not left_geometry.contains(shPoly(polygon)):
                continue
            else:
                poly = shPoly(polygon)
                patches.append(poly)
    
    #pc = PatchCollection(
    #    patches,
    #    facecolor='none',
    #    edgecolor='black',
    #    linewidth=0.5
    #)
    
    return patches
def random_rock(center_x, center_y,  size):
    angles = np.linspace(0, 2*np.pi, np.random.randint(5, 9), endpoint=False)
    radii = size * (0.7 + 0.3*np.random.rand(len(angles)))
    xs = center_x + radii * np.cos(angles)
    ys = center_y + radii * np.sin(angles)
    #loop through existing centers and check if the new rock overlaps with any of them
    
 
    return shPoly(list(zip(xs, ys)))



def draw_riprap(points, density=18, shape_jitter=0,separation = 0.5, smoothness=-0.5):
    geometry = shPoly(points)
    minx, miny, maxx, maxy = geometry.bounds
    centers = []
        # number of rocks
    cx = np.linspace(minx, maxx,density)
    cy = np.linspace(miny, maxy, density)
    X,Y = np.meshgrid(cx,cy)
    grid_points = np.vstack([X.ravel(), Y.ravel()]).T
    for x,y in grid_points:
        #buffer the geometry to avoid rocks being placed on the edge
        geom_buffer = geometry.buffer(5)
        if geom_buffer.intersects(Point(x, y)):
            #add small jitter to points to avoid uniform grid
            x += np.random.uniform(-shape_jitter, shape_jitter)
            y += np.random.uniform(-shape_jitter, shape_jitter)
            centers.append((x, y))

    rocks = voronoi_fill_polygon(centers,minx, miny, maxx, maxy,geometry, point_radius=0.05)
    #determing rocks object type
    rocks_smooth = []
    for rock in rocks:
        rocks_smooth.append(taubin_smooth(rock,factor=separation ,mu = smoothness, steps=6))

    rock_patches = [
        Polygon(list(poly.exterior.coords), closed=True)
        for poly in rocks_smooth
    ]
    pc = PatchCollection(rock_patches,
                    facecolor='lightgrey',
                    linewidth=0.5,
                    edgecolor='black',
                )
    return pc
def create_Mainfigure(main_dict, 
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
                      left_polygon_points, 
                      right_polygon_points, 
                      include_abutment_riprap,
                      density,
                      shape_jitter,
                      separation,
                      smoothness):
    fig, ax = plt.subplots()
    i=0
    ground_line_interpolated = main_dict["gl"]["ground_line"]
    

    #plot sloping abutments if they exist
    if left_polygon_points:
        left_polygon = Polygon(left_polygon_points, closed=False, edgecolor='black',linewidth = 0.0, facecolor='none')
        right_polygon = Polygon(right_polygon_points, closed=False, edgecolor='black',linewidth = 0.0, facecolor='none')

        # Clip the image to the polygon so the texture only fills the shape
        ax.add_patch(left_polygon)
        ax.add_patch(right_polygon)
    if include_abutment_riprap:
        left_riprap = draw_riprap(left_polygon_points, density, shape_jitter,separation,smoothness )
        right_riprap = draw_riprap(right_polygon_points, density, shape_jitter,separation,smoothness )
        ax.add_collection(left_riprap)
        ax.add_collection(right_riprap) 
        
         

    #points at the Bent CL Sta for element labels using the bridge high coord elevation as the y
    for pile_id in all_pile_elements["Bent ID"].tolist():
       
        pier_data = pier_data_dict[pile_id]
        
        ax.text(pier_data['Bent CL Sta'], pier_data['High Chord Elev']+0.25, f'{pile_id}', ha='center', va='bottom', fontsize=10)
    
    cse_data = []
    i=0
    for pier_id in all_pile_elements["Bent ID"].tolist():
        pier_plotting_data_left, pier_plotting_data_right,cse = calculate_pier_data(pier_data_dict, pier_id,cse_data)
        
        ax.plot(*zip(*pier_plotting_data_left), color='black')
        ax.plot(*zip(*pier_plotting_data_right), color='black')
        scour_data_array=main_dict[event]["scour_data"][pier_id]
        
        if pier_id:
            if i == 0:
                try:
                    line, = ax.plot(*zip(*scour_data_array), color='black', linewidth=1.25, label=f'Local Scour (LS)')
                    line.set_dashes([2, 2, 10, 2])
                    line.set_dash_capstyle('round')
                except:
                    pass
                i=i+1
            else:
                try:
                    line, = ax.plot(*zip(*scour_data_array), color='black', linewidth=1.25)
                    line.set_dashes([2, 2, 10, 2])
                    line.set_dash_capstyle('round')
                except:
                    pass
                i=i+1

    #plot cse data as points
  
    
    scour_array_plot = main_dict[event]["total_scour"]
    contract_array_plot = main_dict[event]["contraction_scour"]
    ltd_array_plot = main_dict[event]["ltd"]
    
    
    #plot scour array
    line1, = ax.plot(scour_array_plot[0][0],scour_array_plot[0][1], color='grey', linewidth=1.25, label=f'Total Scour - {event}')
    line1.set_dashes([2, 2, 10, 2])
    line1.set_dash_capstyle('round')


    line2, = ax.plot(contract_array_plot[0][0],contract_array_plot[0][1], color='red', linewidth=1.25, label=f'Contraction Scour - {event}')
    line2.set_dashes([2, 2, 2, 2,10,2])
    line2.set_dash_capstyle('round')
    try:
        if contraction_data['LTD Depth'].values[0] != 0:
            line3, = ax.plot(ltd_array_plot[0][0],ltd_array_plot[0][1], color='black', linewidth=1.25, label=f'LTD')
            line3.set_dashes([2,10,8, 2,10,2])
            line3.set_dash_capstyle('round')
    except:
        pass
        

    try:
        for index, row in pile_data.iterrows():
            ax.plot([row['pile_sta_left_l'], row['pile_sta_left_h']], [row['pile_elev_left_l'], row['pile_elev_left_h']], color='black', linewidth=1.5)
            ax.plot([row['pile_sta_right_l'], row['pile_sta_right_h']], [row['pile_elev_right_l'], row['pile_elev_right_h']], color='black', linewidth=1.5)
    except:
        pass
    
    ax.plot( wse_station, wse_elev, color='blue',linewidth=1,linestyle='--', label=f'WSE - {event}')
    station_marker = ground_line['Offset Station'].sub(wse_station.mean()).abs().idxmin()-6
    ax.plot(ground_line['Offset Station'][station_marker], wse_elev.values[0]+0.5, color='black', marker = "v", markersize=6)
    plt.hlines(y=wse_elev.values[0]-.25,xmin = ground_line['Offset Station'][station_marker]-2, xmax = ground_line['Offset Station'][station_marker]+2, color='black',linewidth=1)
    plt.hlines(y=wse_elev.values[0]-.6,xmin = ground_line['Offset Station'][station_marker]-1, xmax = ground_line['Offset Station'][station_marker]+1, color='black',linewidth=1)
    plt.hlines(y=wse_elev.values[0]-.95,xmin = ground_line['Offset Station'][station_marker]-0.5, xmax = ground_line['Offset Station'][station_marker]+0.5, color='black',linewidth=1)
    
    try:
        ax.scatter([float(x[0]) for x in cse_data],[float(x[1]) for x in cse_data], color='black', marker='.', label=f'CSE')
    except:
        pass
   
    
 
    line1 = list(zip(bridge_low_chord['Bent CL Sta'],bridge_low_chord['Low Chord Elev']))
    line2 = list(zip(bridge_high_chord['Bent CL Sta'],bridge_high_chord['High Chord Elev']))
    polygon_points = line1 + line2[::-1]  # Reverse line2 to close the polygon

    # Create the polygon
    polygon = Polygon(polygon_points, closed=True, edgecolor='black', facecolor='grey', hatch='///', alpha=0.8)
    ax.add_patch(polygon)
    ax.plot(ground_line_interpolated[0][0], ground_line_interpolated[0][1], color='brown', label = "Ground Line")

    plt.axvline(x=0, color='grey',linewidth=.5)
    y_axis_range = ax.get_ylim()
    y_ticks = range(int(y_axis_range[0]),int(y_axis_range[1]),1)

    # Add horizontal ticks
    for y in y_ticks:
        if y % 5 == 0:
            plt.hlines(y=y,xmin = -3, xmax = -1, color='black',linewidth=1)
        else:
            plt.hlines(y=y,xmin = -2, xmax = -1, color='grey',linewidth=0.5)
    plt.xlabel('Station [ft]')
    plt.ylabel('Elevation [ft-NAVD88]')    
    plt.title(event)
    
    

    loc = plticker.MultipleLocator(base=10)
    loc_major = plticker.MultipleLocator(base=50)
    ax.xaxis.set_minor_locator(loc)
    ax.xaxis.set_major_locator(loc_major)
    plt.grid(axis='x', color='grey', linestyle='-', linewidth=0.5)
    #minor grid lines on y axis

    
    plt.grid(axis='y', color='grey', linestyle=':', linewidth=0.5)
    plt.grid(which='minor', linestyle=':', linewidth='0.5', color='gray')
    ax.legend(fancybox=True, framealpha=0.5,loc='lower left')
    plt.gcf().set_size_inches(fig_width, fig_height)
    plt.tight_layout()
    
    for spine in ax.spines.values():
        spine.set_visible(False)
    
    return fig



def calc_scourCondition_stable(cs_condition_mc,interpolated_elev,contraction_data,recur):
    if cs_condition_mc == "LB":

        total_scour = interpolated_elev-contraction_data['CS Live Bed Main Channel - Depth'][recur]

        contraction_elevation_arr = interpolated_elev-contraction_data['CS Live Bed Main Channel - Depth'][recur]

    elif cs_condition_mc == "CW":

        contraction_elevation_arr = interpolated_elev-contraction_data['CS Clear Water Main Channel - Depth'][recur]

        total_scour = interpolated_elev-contraction_data['CS Clear Water Main Channel - Depth'][recur]

    return total_scour, contraction_elevation_arr

def calc_scourCondition_unstable(cs_condition_mc,contraction_data,recur):
    if cs_condition_mc == "LB":
        contract_scour_depth = contraction_data['Thawleg Elevation'].values[0] -contraction_data['CS Live Bed Main Channel - Depth'][recur]
                
    elif cs_condition_mc == "CW":
        contract_scour_depth = contraction_data['Thawleg Elevation'].values[0] -contraction_data['CS Clear Water Main Channel - Depth'][recur]

    return contract_scour_depth

def draw_scourCone_laterallyStable(pier_data, scour_data_df,ground_line, pier_scourCone_shift,scourCone_elev_shift,scour_data_array,recurrance_depth,recurrance_elevation):
    left = pier_data['Bent CL Sta'] - pier_scourCone_shift*(scour_data_df[recurrance_depth].values[0]) - pier_data['Pier Stem Bottom Width']
    right = pier_data['Bent CL Sta'] + pier_scourCone_shift*(scour_data_df[recurrance_depth].values[0]) + pier_data['Pier Stem Bottom Width']
    
    #center = pier_data['Bent CL Sta']
    left_station = ground_line.iloc[(ground_line['Offset Station']-left).abs().argsort()[:2]]
    right_station = ground_line.iloc[(ground_line['Offset Station']-right).abs().argsort()[:2]]
    
    # Append left, center, and right station-elevation pairs
    scour_data_array.append([pier_data['Bent CL Sta'] - pier_scourCone_shift*(scour_data_df[recurrance_depth].values[0]),
                                left_station['Elev'].values[1]+scourCone_elev_shift])
    
    scour_data_array.append([pier_data['Bent CL Sta']-pier_data['Footing Cap Width']/2-.2,
                              scour_data_df[recurrance_elevation].values[0]])         
    
    scour_data_array.append([pier_data['Bent CL Sta']+pier_data['Footing Cap Width']/2+.2, 
                             scour_data_df[recurrance_elevation].values[0]])          
                
    scour_data_array.append([pier_data['Bent CL Sta'] + pier_scourCone_shift*(scour_data_df[recurrance_depth].values[0]),
                                right_station['Elev'].values[1]+scourCone_elev_shift])
    return scour_data_array

def draw_scourCone_laterallyUnstable(pier_data, scour_data_df,ground_line, pier_scourCone_shift,scourCone_elev_shift,scour_data_array,recurrance_depth,recurrance_elevation):
    
    left = pier_data['Bent CL Sta'] - pier_scourCone_shift*(scour_data_df[recurrance_depth].values[0]) - pier_data['Pier Stem Bottom Width']
    
    left_station = ground_line.iloc[(ground_line['Offset Station']-left).abs().argsort()[:2]]
    
    scour_data_array.append([pier_data['Bent CL Sta'] - pier_scourCone_shift*(scour_data_df[recurrance_depth].values[0]),
                                left_station['Elev'].values[1]+scourCone_elev_shift])
    
    scour_data_array.append([pier_data['Bent CL Sta']-pier_data['Footing Cap Width']/2-.2, 
                             scour_data_df[recurrance_elevation].values[0]])    
         
    scour_data_array.append([pier_data['Bent CL Sta']+pier_data['Footing Cap Width']/2+.2, 
                             scour_data_df[recurrance_elevation].values[0]])   
                       
    scour_data_array.append([pier_data['Bent CL Sta'] + pier_scourCone_shift*(scour_data_df[recurrance_depth].values[0]),
                                left_station['Elev'].values[1]+scourCone_elev_shift])
    
    return scour_data_array
    

def calculate_scour_data(pier_data_dict,pier_id, scour_data_df,ground_line, recur,pier_scourCone_shift,scourCone_elev_shift,lateral_stability):
    """
    Calculates the scour data for a given pier based on its ID and the year.
    Args:
        pier_data_dict (dict): Dictionary containing pier data.
        pier_id (str): ID of the pier.
        scour_data_df (DataFrame): DataFrame containing scour data.
        ground_line (DataFrame): DataFrame containing ground line data.
        year (list): List containing recurrence interval data for the year.
    Returns:
        list: List containing the calculated scour data for the pier.
    """
    #try:
    
    scour_data_array = []
    pier_data = pier_data_dict[pier_id]
    scour_data_df = scour_data_df[scour_data_df['Bent ID'] == pier_id]
    if scour_data_df.empty:
        pass
    else:
        if recur == 0:
            if lateral_stability == "Yes":
                recurrance_depth = "Scour Depth 100yr"
                recurrance_elevation = "Scour Elevation 100yr"

                scour_data_array=draw_scourCone_laterallyStable(pier_data, scour_data_df,ground_line,pier_scourCone_shift,scourCone_elev_shift,scour_data_array,recurrance_depth,recurrance_elevation)
            
                return scour_data_array
            elif lateral_stability == "No":
                recurrance_depth = "Scour Depth 100yr"
                recurrance_elevation = "Scour Elevation 100yr"

                scour_data_array=draw_scourCone_laterallyUnstable(pier_data, scour_data_df,ground_line,pier_scourCone_shift,scourCone_elev_shift,scour_data_array,recurrance_depth,recurrance_elevation)
                return scour_data_array
        if recur == 1:
            if lateral_stability == "Yes":
                recurrance_depth = "Scour Depth 500yr"
                recurrance_elevation = "Scour Elevation 500yr"
                scour_data_array=draw_scourCone_laterallyStable(pier_data, scour_data_df,ground_line,pier_scourCone_shift,scourCone_elev_shift,scour_data_array,recurrance_depth,recurrance_elevation)

                return scour_data_array
            
            elif lateral_stability == "No":

                recurrance_depth = "Scour Depth 500yr"
                recurrance_elevation = "Scour Elevation 500yr"

                scour_data_array=draw_scourCone_laterallyUnstable(pier_data, scour_data_df,ground_line, pier_scourCone_shift,scourCone_elev_shift,scour_data_array,recurrance_depth,recurrance_elevation)
            
                return scour_data_array
        
            
def adjust_scourCone(contraction_station,total_scour_plot,scour_data_copy,left_tieIn_shift,right_tieIn_shift):
    scour_array_plot = np.array([contraction_station,total_scour_plot])
    for station in scour_data_copy:
        contraction_station_df = pd.DataFrame(contraction_station, columns=['Offset Station'])
        left = min(contraction_station_df['Offset Station'], key=lambda x: abs(x - station[0][0]))
        right = min(contraction_station_df['Offset Station'], key=lambda x: abs(x - station[3][0]))
        left_index = contraction_station_df['Offset Station'][contraction_station_df['Offset Station'] == left].index.tolist()
        right_index = contraction_station_df['Offset Station'][contraction_station_df['Offset Station'] == right].index.tolist()
        scour_array_plot[0][left_index[0]+left_tieIn_shift:right_index[0]+right_tieIn_shift] = np.nan
        scour_array_plot[1][left_index[0]+left_tieIn_shift:right_index[0]+right_tieIn_shift] = np.nan
        
    return scour_array_plot
def draw_abutments(toe_elevation_left,toe_elevation_right, toe_sta_left, toe_sta_right,rr_depth,deck_elev, deck_length_left, deck_length_right, deck_sta_left, deck_sta_right,toe_key_length ):
    abutment_data_dict = {}
    abutment_data_dict = {"left":{"deck_second":(deck_sta_left,deck_elev),
                 "deck_first":(deck_sta_left+deck_length_left,deck_elev),
                 "connection_upper":[(toe_sta_left, toe_elevation_left),(deck_sta_left+deck_length_left, deck_elev)],
                 "toe_first":(toe_sta_left, toe_elevation_left),
                 "toe_second":(toe_sta_left+toe_key_length ,toe_elevation_left),
                 "toe_third":(toe_sta_left+toe_key_length ,toe_elevation_left-rr_depth), 
                 "toe_forth":(toe_sta_left-toe_key_length , toe_elevation_left-rr_depth),
                 "connection_lower":[(toe_sta_left-deck_length_left+rr_depth, toe_elevation_left-rr_depth),(deck_sta_left+rr_depth, deck_elev-rr_depth)],
                 "deck_last":(deck_sta_left+deck_length_left-toe_key_length, deck_elev-rr_depth),
                 "deck_third":(deck_sta_left, deck_elev-rr_depth),

                 },
                 "right":{"deck_second":(deck_sta_right,deck_elev),
                    "deck_first":(deck_sta_right-deck_length_right,deck_elev),
                    "connection_upper":[(toe_sta_right, toe_elevation_right),(deck_sta_right-deck_length_right, deck_elev)],
                    "toe_first":(toe_sta_right, toe_elevation_right),
                    "toe_second":(toe_sta_right-toe_key_length , toe_elevation_right),
                    "toe_third":(toe_sta_right-toe_key_length ,toe_elevation_right-rr_depth),
                    "toe_forth":(toe_sta_right+toe_key_length , toe_elevation_right-rr_depth),
                    "connection_lower":[(toe_sta_right+deck_length_right-rr_depth,toe_elevation_right-rr_depth),(deck_sta_right-deck_length_right+rr_depth, deck_elev-rr_depth)],
                    "deck_last":(deck_sta_right-deck_length_right+toe_key_length, deck_elev-rr_depth),
                    "deck_third":(deck_sta_right, deck_elev-rr_depth),
                    }
                 }
    left_abutment = abutment_data_dict['left']
    right_abutment = abutment_data_dict['right']
    #generate polygon from points in abutment data dict and add to plot
    right_polygon_points = [right_abutment['toe_first'], right_abutment['toe_second'], right_abutment['toe_third'], right_abutment['toe_forth'],right_abutment["deck_last"], right_abutment['deck_third'], right_abutment['deck_second'], right_abutment['deck_first']]
    left_polygon_points = [left_abutment['toe_first'], left_abutment['toe_second'], left_abutment['toe_third'], left_abutment['toe_forth'],left_abutment["deck_last"], left_abutment['deck_third'], left_abutment['deck_second'], left_abutment['deck_first']]
    
    return left_polygon_points,  right_polygon_points, abutment_data_dict
def generate_irregular_shape( left_p_x,left_p_y,rr_size,num_points=4):
    """
    Generate an irregular 2D closed shape by sampling points at random distances
    from the origin with random angles.
    """
    rand_x = []
    rand_y = []
    if num_points < 3:
        raise ValueError("An irregular shape must have at least 3 points.")

    # Random angles (sorted so the polygon does not self-intersect)
    
    for x , y in zip(left_p_x,left_p_y):
        
        rand_x.append([np.random.uniform(x-rr_size/2, x+rr_size/2,num_points),np.random.uniform(y-rr_size/2, y+rr_size/2, num_points)])
        rand_y.append(np.random.uniform(y-rr_size/2, y+rr_size/2, num_points))
        
    angles_x = rand_x
   
   
    angles_y = rand_y
   
    
    

    # Random radius for each angle
    

    return rand_x  # shape (num_points, 2)

def get_top_y(x, slope, intercept):
    return slope * x + intercept
def calculate_slope_intercept(x_min, x_max, y_min, y_max):
    slope = (y_max - y_min) / (x_max - x_min)
    intercept = y_min - slope * x_min
    return slope, intercept

def get_bottom_y(x, slope, intercept, rr_depth):
    return get_top_y(x, slope, intercept) - rr_depth



def draw_totalScour(contraction_station,total_scour_arr,left_idx,left_abut_shift,pier_data_dict,all_pile_elements,ground_line,right_idx,right_abut_shift,contract_elev,left_abut_match,right_abut_match,recur,lateral_stability):
    if recur == 0:
        if lateral_stability == "Yes":
            total_scour_plot = np.array([contraction_station,total_scour_arr])
            total_scour_plot[1][:(left_idx+left_abut_shift)] = [pier_data_dict[all_pile_elements['Bent ID'][0]]['Scour Elevation 100yr'] for i in range(len(ground_line['Offset Station'][:(left_idx+left_abut_shift)]))]
            total_scour_plot[1][(right_idx+right_abut_shift):] =[pier_data_dict[all_pile_elements['Bent ID'][1]]['Scour Elevation 100yr'] for i in range(len(total_scour_plot[0])-(right_idx+right_abut_shift))]
            total_scour_plot[1][left_idx+left_abut_shift:right_idx+right_abut_shift] = [contract_elev[0] for i in range((right_idx+right_abut_shift)-(left_idx+left_abut_shift))]
            total_scour_plot[1][left_idx+left_abut_match:left_idx+left_abut_shift] = np.nan
            total_scour_plot[0][left_idx+left_abut_match:left_idx+left_abut_shift] =np.nan
            
            total_scour_plot[0][left_idx+left_abut_match:left_idx+left_abut_shift+left_abut_match] =np.nan
            total_scour_plot[1][right_idx+right_abut_shift:right_idx+right_abut_match] = np.nan
            total_scour_plot[0][right_idx+right_abut_shift:right_idx+right_abut_match] =np.nan
            total_scour_plot = total_scour_plot[:, ~np.isnan(total_scour_plot).any(axis=0)]
            return total_scour_plot
        elif lateral_stability == "No":
            total_scour_plot = np.array([contraction_station,total_scour_arr])
            total_scour_plot[1][:(left_idx+left_abut_shift)] = [pier_data_dict[all_pile_elements['Bent ID'][0]]['Scour Elevation 100yr'] for i in range(len(ground_line['Offset Station'][:(left_idx+left_abut_shift)]))]
            total_scour_plot[1][(right_idx+right_abut_shift):] =[pier_data_dict[all_pile_elements['Bent ID'][1]]['Scour Elevation 100yr'] for i in range(len(total_scour_plot[0])-(right_idx+right_abut_shift))]
            total_scour_plot[1][left_idx+left_abut_shift:right_idx+right_abut_shift] = [contract_elev[0] for i in range((right_idx+right_abut_shift)-(left_idx+left_abut_shift))]
            total_scour_plot[1][left_idx+left_abut_match:left_idx+left_abut_shift] = np.nan
            total_scour_plot[0][left_idx+left_abut_match:left_idx+left_abut_shift] =np.nan
       
            total_scour_plot[0][left_idx+left_abut_match:left_idx+left_abut_shift+left_abut_match] =np.nan
            total_scour_plot[1][right_idx+right_abut_shift:right_idx+right_abut_match] = np.nan
            total_scour_plot[0][right_idx+right_abut_shift:right_idx+right_abut_match] =np.nan
            total_scour_plot = total_scour_plot[:, ~np.isnan(total_scour_plot).any(axis=0)]
            return total_scour_plot
    if recur == 1:
        total_scour_plot = np.array([contraction_station,total_scour_arr])
        total_scour_plot[1][:(left_idx+left_abut_shift)] = [pier_data_dict[all_pile_elements['Bent ID'][0]]['Scour Elevation 500yr'] for i in range(len(ground_line['Offset Station'][:(left_idx+left_abut_shift)]))]
        total_scour_plot[1][(right_idx+right_abut_shift):] =[pier_data_dict[all_pile_elements['Bent ID'][1]]['Scour Elevation 500yr'] for i in range(len(total_scour_plot[0])-(right_idx+right_abut_shift))]
        total_scour_plot[1][left_idx+left_abut_shift:right_idx+right_abut_shift] = [contract_elev[0] for i in range((right_idx+right_abut_shift)-(left_idx+left_abut_shift))]

        total_scour_plot[1][left_idx+left_abut_match:left_idx+left_abut_shift] = np.nan
        total_scour_plot[0][left_idx+left_abut_match:left_idx+left_abut_shift] =np.nan
        total_scour_plot[1][right_idx+right_abut_shift:right_idx+right_abut_match] = np.nan
        total_scour_plot[0][right_idx+right_abut_shift:right_idx+right_abut_match] =np.nan
        total_scour_plot = total_scour_plot[:, ~np.isnan(total_scour_plot).any(axis=0)]
        return total_scour_plot
def clean_contractionScour(contract_array_plot,left_idx,left_abut_shift,right_idx,right_abut_shift,left_abut_match,right_abut_match):
    contract_array_plot[0][:left_idx+left_abut_shift+left_abut_match] = np.nan
    contract_array_plot[1][:left_idx+left_abut_shift+left_abut_match] = np.nan
    contract_array_plot[0][right_idx+right_abut_match+right_abut_shift:] = np.nan
    contract_array_plot[1][right_idx+right_abut_match+right_abut_shift:] = np.nan

    return contract_array_plot

def clean_LTD(ltd_array_plot,left_idx,right_idx,left_abut_match,right_abut_match):
    
    ltd_array_plot[0][:left_idx+left_abut_match] = np.nan
    ltd_array_plot[1][:left_idx+left_abut_match] = np.nan
    ltd_array_plot[0][right_idx+right_abut_match:] = np.nan
    ltd_array_plot[1][right_idx+right_abut_match:] = np.nan
    #ltd_array_plot = ltd_array_plot[:, ~np.isnan(ltd_array_plot).any(axis=0)]

    return ltd_array_plot

def calculate_pier_data(pier_data_dict,pier_id,cse_data):
    """
    Calculates the plotting data for a pier based on its ID.
    Args:
        pier_data_dict (dict): Dictionary containing pier data.
        pier_id (str): ID of the pier.
    Returns:
        tuple: Two lists containing the plotting data for the left and right sides of the pier.
    """
    # Initialize lists to hold the plotting data for the left and right sides of the pier
    pier_plotting_data_left = []
    pier_plotting_data_right = []
    cse_data 
    
    pier_data = pier_data_dict[pier_id]
    #x1, y1
    # Calculate the plotting data for the left and right sides of the pier by taking the pier data and calculating the coordinates based on the pier stem top width, bottom width, footing cap width, and footing width.
    pier_plotting_data_left.append([pier_data['Bent CL Sta']-(pier_data['Pier Stem Top Width']/2),pier_data['Low Chord Elev']])
    #x2, y2
    pier_plotting_data_left.append([pier_data['Bent CL Sta']-(pier_data['Pier Stem Bottom Width']/2),(pier_data['Bottom of Footing Elev'] + pier_data['Footing Cap Height'] + pier_data['Footing Height'])])
    #x3, y3
    pier_plotting_data_left.append([pier_data['Bent CL Sta']-pier_data['Footing Cap Width']/2,(pier_data['Bottom of Footing Elev'] + pier_data['Footing Cap Height'] + pier_data['Footing Height'])])
    #x4, y4
    pier_plotting_data_left.append([pier_data['Bent CL Sta']-pier_data['Footing Cap Width']/2,(pier_data['Bottom of Footing Elev']+pier_data['Footing Height'])])
    #x5, y5
    pier_plotting_data_left.append([pier_data['Bent CL Sta']-(pier_data['Footing Width']/2),(pier_data['Bottom of Footing Elev']+pier_data['Footing Height'])])
    #x6, y6
    pier_plotting_data_left.append([pier_data['Bent CL Sta']-(pier_data['Footing Width']/2),pier_data['Bottom of Footing Elev']])
    #x7, y7
    pier_plotting_data_left.append([pier_data['Bent CL Sta'],pier_data['Bottom of Footing Elev']])


    #x1, y1
    pier_plotting_data_right.append([pier_data['Bent CL Sta']+(pier_data['Pier Stem Top Width']/2),pier_data['Low Chord Elev']])
    #x2, y2
    pier_plotting_data_right.append([pier_data['Bent CL Sta']+(pier_data['Pier Stem Bottom Width']/2),(pier_data['Bottom of Footing Elev'] + pier_data['Footing Cap Height'] + pier_data['Footing Height'])])
    #x3, y3
    pier_plotting_data_right.append([pier_data['Bent CL Sta']+pier_data['Footing Cap Width']/2,(pier_data['Bottom of Footing Elev'] + pier_data['Footing Cap Height'] + pier_data['Footing Height'])])
    #x4, y4
    pier_plotting_data_right.append([pier_data['Bent CL Sta']+pier_data['Footing Cap Width']/2,(pier_data['Bottom of Footing Elev']+pier_data['Footing Height'])])
    #x5, y5
    pier_plotting_data_right.append([pier_data['Bent CL Sta']+(pier_data['Footing Width']/2),(pier_data['Bottom of Footing Elev']+pier_data['Footing Height'])])
    #x6, y6
    pier_plotting_data_right.append([pier_data['Bent CL Sta']+(pier_data['Footing Width']/2),pier_data['Bottom of Footing Elev']])
    #x7, y7
    pier_plotting_data_right.append([pier_data['Bent CL Sta'],pier_data['Bottom of Footing Elev']])
    cse_data.append([pier_data['Bent CL Sta'], pier_data['cse']])

    return pier_plotting_data_left, pier_plotting_data_right,cse_data
