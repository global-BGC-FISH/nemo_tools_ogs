import numpy as np
import xarray as xr
import matplotlib.pyplot as plt
import cartopy.crs as ccrs
import cartopy.feature as cfeature
import xarray as xr
import matplotlib as mpl
from mpl_toolkits.axes_grid1.inset_locator import inset_axes
import pandas as pd


#model output
output = 'bfm_mean.csv'
ds_model = pd.read_csv(output)
model_time = ds_model.index.values
model_time=15+np.arange(0, 360, 30,dtype=int) #add 15 days to make it 360 days, the 58



#cmems dataset
cmems = 'cmems_means.csv'
ds_cmems = pd.read_csv(cmems)
cmems_time = ds_cmems.index.values


# biomes dataset for cmems
biomes = 'Time_Varying_Biomes.MITgcm_2.8.nc'
ds_biomes = xr.open_dataset(biomes)
ds_biomes = ds_biomes.isel(year=0)
mean_biomes = ds_biomes.MeanBiomes.values

#increase the dimension of mean biomes from (lat,lon) to (time,lat,lon) to match the dimension of ds_cmems.CHL
#time_mean_biomes = np.tile(mean_biomes, (len(cmems_time), 1, 1))


#construct a figure with 6 columns and 3 rows
fig = plt.figure(figsize=(20, 20))
axs = []
nrows, ncols = 6, 3
#mean_biomes is a gobal map with values from 1 to 17, each value idetifies a region
#do the mean of ds_cmems in each region and plot it
for i in range(1, 18):
    print('doing region', i)
    #get the mean of ds_cmems in each region
    ax = fig.add_subplot(nrows, ncols, i)
    axs.append(ax)
    mean_cmems = ds_cmems[str(i)].values
    mean_model = ds_model[str(i)].values
    # time and mean are missing 3 days to make it 360 days, the 58
    ax.plot(cmems_time, mean_cmems, label='CMEMS-mean', color='k', linestyle='--',alpha=0.5)
    ax.plot(model_time, mean_model, label='BFM-mean', color='r', linestyle='-',alpha=0.5)
    minor_ticks = np.arange(0, 390, 30,dtype=int)
    major_ticks = np.arange(15, 360, 30,dtype=int)
    months = ['J', 'F', 'M', 'A', 'M', 'J', 'J', 'A', 'S', 'O', 'N', 'D']
    ax.set_xticks(minor_ticks, minor=True)
    ax.set_xticks(major_ticks, minor=False)
    ax.set_xticklabels(months, minor=False)

    handles, labels = ax.get_legend_handles_labels()
    fig.legend(handles, labels, loc='upper center')

    ax.set_title(f'Region {i}')
    ax.set_ylim(0.07, 4.)
    # Get subplot's position in figure coordinates
    pos = ax.get_position()
    x0, y0 = pos.x0, pos.y0
    width, height = pos.width, pos.height
    # Define inset size relative to the subplot size
    inset_width = 0.3 * width
    inset_height = 0.3 * height
    inset_x = x0 + 0.01 * width
    inset_y = y0 + 0.7 * height

    # put the inset in the center of subplot for i in [4,5,8,10,11,15,16,17]
    if i in [4,5,8,10,11,15,16,17]:
        inset_x = x0 + 0.5 * width - 0.5 * inset_width
        inset_y = y0 + 0.5 * height - 0.5 * inset_height

    # Create the inset axis in the top-right corner
    axins = fig.add_axes([inset_x, inset_y, inset_width, inset_height],
                         projection=ccrs.PlateCarree())
    #plot the region where time_mean_biomes == i in black
    lon = ds_biomes.lon.values[0,:]
    lat = ds_biomes.lat.values[:,0]
    lon2d, lat2d = np.meshgrid(lon, lat)
    axins.coastlines()
    # Plot mask where mean == 1 in black
    mask = (mean_biomes == float(i))